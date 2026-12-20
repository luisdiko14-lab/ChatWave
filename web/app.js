(() => {
  const $ = (selector) => document.querySelector(selector);
  const API = window.location.origin;
  let token = localStorage.getItem("chatwave_token");
  let me = null, activeConversation = null, socket = null, reconnectTimer = null;
  let registering = false;
  const waveAiHistory = [];
  const renderedMessageIds = new Set();
  const authPanel = $("#authPanel"), chatView = $("#chatView");
  const messages = $("#messages"), input = $("#messageInput"), connection = $("#connection");

  async function request(path, options = {}) {
    const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
    if (token) headers.Authorization = "Bearer " + token;
    const response = await fetch(API + path, { ...options, headers });
    const raw = await response.text();
    let data = {};
    try { data = raw ? JSON.parse(raw) : {}; } catch { data = { detail: raw || "Unexpected server response" }; }
    if (!response.ok) {
      if (response.status === 401 && token) logout(false);
      throw new Error(data.detail || "Request failed (" + response.status + ")");
    }
    return data;
  }
  function showError(target, error) { target.textContent = error.message || String(error); }
  function escapeText(value) { return String(value ?? ""); }

  function setAuthMode(register) {
    registering = register;
    $("#authTitle").textContent = register ? "Create your account" : "Welcome back";
    $("#authSubmit").textContent = register ? "Create account" : "Sign in";
    $("#nameField").hidden = !register;
    $("#authName").required = register;
    $("#authPassword").autocomplete = register ? "new-password" : "current-password";
    $("#authToggle").textContent = register ? "Already have an account? Sign in" : "Need an account? Register";
    $("#authError").textContent = "";
  }
  $("#authToggle").addEventListener("click", () => setAuthMode(!registering));
  $("#authForm").addEventListener("submit", async (event) => {
    event.preventDefault(); $("#authError").textContent = "";
    const payload = { email: $("#authEmail").value.trim(), password: $("#authPassword").value };
    if (registering) payload.display_name = $("#authName").value.trim();
    try {
      const result = await request(registering ? "/auth/register" : "/auth/login", {
        method: "POST", body: JSON.stringify(payload)
      });
      token = result.access_token; localStorage.setItem("chatwave_token", token);
      me = result.user; await enterChat();
    } catch (error) { showError($("#authError"), error); }
  });

  function logout(show = true) {
    token = null; me = null; activeConversation = null;
    localStorage.removeItem("chatwave_token");
    if (socket) { socket.close(); socket = null; }
    clearTimeout(reconnectTimer);
    authPanel.hidden = false; chatView.hidden = true;
    $("#logout").hidden = true; $("#waveAiOpen").hidden = true;
    $("#profileName").textContent = "Not signed in";
    $("#profileEmail").textContent = "Create an account or sign in";
    if (show) setAuthMode(false);
  }
  $("#logout").addEventListener("click", () => logout());
  $("#waveAiOpen").addEventListener("click", () => $("#waveAiDialog").showModal());
  $("#closeWaveAI").addEventListener("click", () => $("#waveAiDialog").close());
  function showNewChatDialog() { $("#newChatError").textContent = ""; $("#newChatDialog").showModal(); }
  $("#newChat").addEventListener("click", showNewChatDialog);
  $("#mobileNewChat").addEventListener("click", showNewChatDialog);
  $("#cancelNewChat").addEventListener("click", () => $("#newChatDialog").close());

  async function enterChat() {
    authPanel.hidden = true; chatView.hidden = false; $("#logout").hidden = false; $("#waveAiOpen").hidden = false;
    $("#profileName").textContent = me.display_name;
    $("#profileEmail").textContent = me.email;
    $("#profileAvatar").textContent = me.display_name.slice(0, 1).toUpperCase();
    await loadConversations();
  }
  async function loadConversations() {
    const list = $("#conversationList"); list.replaceChildren();
    const conversations = await request("/conversations");
    if (!conversations.length) {
      const note = document.createElement("p"); note.className = "sidebar-note"; note.textContent = "No conversations yet. Select + New chat to begin."; list.append(note); return;
    }
    for (const conversation of conversations) {
      const button = document.createElement("button"); button.className = "room" + (activeConversation?.id === conversation.id ? " active" : "");
      const avatar = document.createElement("span"); avatar.className = "avatar violet"; avatar.textContent = conversation.kind === "group" ? "GR" : "DM";
      const details = document.createElement("span"); const title = document.createElement("b");
      title.textContent = conversation.title || (conversation.kind === "group" ? "Group conversation" : "Direct message");
      const preview = document.createElement("small"); preview.textContent = conversation.last_message || "No messages yet";
      details.append(title, preview); button.append(avatar, details);
      button.addEventListener("click", () => openConversation(conversation));
      list.append(button);
    }
  }
  async function openConversation(conversation) {
    activeConversation = conversation;
    if (socket) { socket.close(); socket = null; }
    clearTimeout(reconnectTimer);
    $("#chatTitle").textContent = conversation.title || (conversation.kind === "group" ? "Group conversation" : "Direct message");
    $("#chatSubtitle").textContent = conversation.member_count + " members";
    input.disabled = false; $("#sendButton").disabled = false;
    messages.replaceChildren(); renderedMessageIds.clear();
    const history = await request("/conversations/" + encodeURIComponent(conversation.id) + "/messages");
    if (activeConversation?.id !== conversation.id) return;
    if (!history.length) showEmpty("No messages yet. Say hello!");
    for (const message of history) renderMessage(message);
    await loadConversations();
    connectSocket(conversation.id);
  }
  function showEmpty(text) {
    const card = document.createElement("div"); card.className = "welcome-card";
    const heading = document.createElement("h2"); heading.textContent = text; card.append(heading); messages.append(card);
  }
  function renderMessage(message) {
    if (message.id && renderedMessageIds.has(message.id)) return;
    if (message.id) renderedMessageIds.add(message.id);
    messages.querySelector(".welcome-card")?.remove();
    const item = document.createElement("article");
    item.className = "message" + (message.sender_id === me?.id ? " own-message" : "");
    const meta = document.createElement("div"); meta.className = "meta";
    const date = message.created_at ? new Date(message.created_at).toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"}) : "";
    meta.textContent = (message.sender_id === me?.id ? "You" : message.sender_name || "Member") + (date ? " · " + date : "");
    const body = document.createElement("div"); body.textContent = escapeText(message.body);
    item.append(meta, body); messages.append(item); messages.scrollTop = messages.scrollHeight;
  }
  function connectSocket(conversationId) {
    const scheme = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(scheme + "//" + location.host + "/ws/conversations/" + encodeURIComponent(conversationId) + "?token=" + encodeURIComponent(token));
    socket = ws;
    ws.addEventListener("open", () => { if (socket === ws) { $("#socketStatus").textContent = "Live"; $("#socketStatus").classList.add("online"); connection.textContent = "Live connection established."; } });
    ws.addEventListener("message", (event) => {
      if (socket !== ws || activeConversation?.id !== conversationId) return;
      try { const data = JSON.parse(event.data); if (data.type === "message") renderMessage(data.message); }
      catch { connection.textContent = "Received an invalid message event."; }
    });
    ws.addEventListener("close", () => {
      if (socket !== ws) return;
      $("#socketStatus").textContent = "Reconnecting"; $("#socketStatus").classList.remove("online");
      connection.textContent = "Live connection lost. Reconnecting…";
      reconnectTimer = setTimeout(() => { if (activeConversation?.id === conversationId && token) connectSocket(conversationId); }, 2500);
    });
    ws.addEventListener("error", () => { $("#socketStatus").textContent = "Offline"; connection.textContent = "Live updates unavailable. Sending still uses the API."; });
  }
  function addWaveAiBubble(role, text) {
    const bubble = document.createElement("div");
    bubble.className = "wave-ai-bubble " + role;
    bubble.textContent = text;
    $("#waveAiMessages").append(bubble);
    $("#waveAiMessages").scrollTop = $("#waveAiMessages").scrollHeight;
    return bubble;
  }
  $("#waveAiForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const prompt = $("#waveAiInput").value.trim();
    if (!prompt || !token) return;
    $("#waveAiInput").value = "";
    waveAiHistory.push({ role: "user", content: prompt });
    addWaveAiBubble("user", prompt);
    const pending = addWaveAiBubble("assistant", "Thinking…");
    $("#waveAiSend").disabled = true;
    $("#waveAiStatus").textContent = "Wave AI is thinking…";
    try {
      const result = await request("/ai/chat", {
        method: "POST",
        body: JSON.stringify({ messages: waveAiHistory.slice(-20) })
      });
      pending.textContent = result.answer;
      waveAiHistory.push({ role: "assistant", content: result.answer });
      $("#waveAiStatus").textContent = "Powered by " + result.model;
    } catch (error) {
      pending.textContent = error.message;
      pending.classList.add("error");
      waveAiHistory.pop();
      $("#waveAiStatus").textContent = "Wave AI request failed.";
    } finally { $("#waveAiSend").disabled = false; $("#waveAiInput").focus(); }
  });
  $("#composer").addEventListener("submit", async (event) => {
    event.preventDefault();
    const body = input.value.trim();
    if (!body || !activeConversation) return;
    const conversationId = activeConversation.id;
    input.disabled = true; $("#sendButton").disabled = true;
    try {
      const sent = await request("/conversations/" + encodeURIComponent(conversationId) + "/messages", {
        method: "POST", body: JSON.stringify({ body, message_type: "text" })
      });
      renderMessage(sent);
      input.value = "";
      await loadConversations();
    } catch (error) { connection.textContent = error.message; }
    finally { input.disabled = false; $("#sendButton").disabled = false; input.focus(); }
  });
  $("#newChatForm").addEventListener("submit", async (event) => {
    event.preventDefault(); $("#newChatError").textContent = "";
    try {
      const email = $("#recipientEmail").value.trim();
      const recipient = await request("/users/search?email=" + encodeURIComponent(email));
      if (recipient.id === me.id) throw new Error("You cannot start a conversation with yourself.");
      const conversation = await request("/conversations", {
        method: "POST", body: JSON.stringify({ kind: "direct", member_ids: [recipient.id] })
      });
      $("#newChatDialog").close(); $("#recipientEmail").value = "";
      await loadConversations(); await openConversation(conversation);
    } catch (error) { showError($("#newChatError"), error); }
  });

  (async function init() {
    setAuthMode(false);
    if (!token) return;
    try { me = await request("/users/me"); await enterChat(); }
    catch (error) { logout(false); $("#authError").textContent = error.message; }
  })();
})();