(() => {
  const $ = (selector) => document.querySelector(selector);
  const API = window.location.origin;
  let token = localStorage.getItem("chatwave_token");
  let me = null, activeConversation = null, socket = null, reconnectTimer = null;
  let registering = false;
  let callPeer = null, callPeerId = null, callId = null, localStream = null;
  let pendingIce = [];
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
    try {
      data = raw ? JSON.parse(raw) : {};
    } catch {
      const looksLikeCloudflare = /Cloudflare Tunnel error|Error\\s*1033|cf-error-details/i.test(raw);
      const looksLikeNginx = /405 Not Allowed|nginx\\//i.test(raw);
      data = {
        detail: looksLikeCloudflare
          ? "The ChatWave preview tunnel is offline or was replaced. Open the newest successful Cloudflare Preview run in GitHub Actions and use its current preview URL."
          : looksLikeNginx
            ? "The preview proxy could not route this API request. Refresh after the latest ChatWave preview deploys."
            : "The server returned an unexpected non-JSON response (" + response.status + ")."
      };
    }
    if (!response.ok) {
      if (response.status === 401 && token) logout(false);
      throw new Error(data.detail || "Request failed (" + response.status + ")");
    }
    return data;
  }
  function showError(target, error) { target.textContent = error.message || String(error); }
  function escapeText(value) { return String(value ?? ""); }

  const ACCOUNTS_KEY = "chatwave_accounts";
  function savedAccounts() {
    try { const value = JSON.parse(localStorage.getItem(ACCOUNTS_KEY) || "[]"); return Array.isArray(value) ? value : []; }
    catch { return []; }
  }
  function rememberAccount(profile, accessToken) {
    if (!profile?.id || !accessToken) return;
    const accounts = savedAccounts().filter(item => item.id !== profile.id);
    accounts.unshift({ id: profile.id, email: profile.email, display_name: profile.display_name, token: accessToken });
    localStorage.setItem(ACCOUNTS_KEY, JSON.stringify(accounts.slice(0, 8)));
  }
  function showAccountChooser() {
    const list = $("#savedAccounts"); list.replaceChildren();
    for (const account of savedAccounts()) {
      const button = document.createElement("button"); button.type = "button"; button.className = "directory-user";
      const name = document.createElement("b"); name.textContent = account.display_name || "ChatWave account";
      const email = document.createElement("small"); email.textContent = account.email || "";
      button.append(name, email);
      button.addEventListener("click", async () => {
        $("#accountsDialog").close();
        if (socket) { socket.close(); socket = null; }
        clearTimeout(reconnectTimer); activeConversation = null; waveAiHistory.length = 0; $("#waveAiMessages").replaceChildren();
        token = account.token; localStorage.setItem("chatwave_token", token);
        try { me = await request("/users/me"); rememberAccount(me, token); await enterChat(); }
        catch (error) { localStorage.removeItem("chatwave_token"); token = null; $("#authPanel").hidden = false; $("#chatView").hidden = true; $("#authError").textContent = "Could not switch to this account: " + error.message; }
      });
      list.append(button);
    }
    $("#accountsDialog").showModal();
  }
  $("#switchAccount").addEventListener("click", showAccountChooser);
  $("#switchAccountTop").addEventListener("click", showAccountChooser);
  $("#closeAccounts").addEventListener("click", () => $("#accountsDialog").close());
  $("#addAccount").addEventListener("click", () => {
    $("#accountsDialog").close();
    if (me && token) rememberAccount(me, token);
    waveAiHistory.length = 0; $("#waveAiMessages").replaceChildren();
    token = null; me = null; activeConversation = null;
    if (socket) { socket.close(); socket = null; }
    clearTimeout(reconnectTimer);
    localStorage.removeItem("chatwave_token");
    authPanel.hidden = false; chatView.hidden = true;
    $("#logout").hidden = true; $("#switchAccount").hidden = true; $("#switchAccountTop").hidden = true; $("#waveAiOpen").hidden = true;
    setAuthMode(false); $("#authEmail").value = ""; $("#authPassword").value = "";
    $("#authError").textContent = "Sign in to another account, or create a new one.";
  });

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
      me = result.user; rememberAccount(me, token); await enterChat();
    } catch (error) { showError($("#authError"), error); }
  });

  function logout(show = true) {
    token = null; me = null; activeConversation = null;
    localStorage.removeItem("chatwave_token");
    if (socket) { socket.close(); socket = null; }
    clearTimeout(reconnectTimer);
    authPanel.hidden = false; chatView.hidden = true;
    $("#logout").hidden = true; $("#switchAccount").hidden = true; $("#switchAccountTop").hidden = true; $("#waveAiOpen").hidden = true;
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

  const openUsersDirectory = () => { $("#userSearchInput").value = ""; $("#usersResults").replaceChildren(); $("#usersStatus").textContent = "Type at least 2 characters."; $("#usersDialog").showModal(); $("#userSearchInput").focus(); };
  $("#usersOpen").addEventListener("click", openUsersDirectory);
  $("#usersOpenTop").addEventListener("click", openUsersDirectory);
  $("#closeUsers").addEventListener("click", () => $("#usersDialog").close());
  let userSearchTimer = null;
  $("#userSearchInput").addEventListener("input", () => {
    clearTimeout(userSearchTimer);
    const query = $("#userSearchInput").value.trim();
    const results = $("#usersResults"); results.replaceChildren();
    if (query.length < 2) { $("#usersStatus").textContent = "Type at least 2 characters."; return; }
    $("#usersStatus").textContent = "Searching…";
    userSearchTimer = setTimeout(async () => {
      try {
        const users = await request("/users?q=" + encodeURIComponent(query) + "&limit=30");
        results.replaceChildren();
        if (!users.length) { $("#usersStatus").textContent = "No matching users found."; return; }
        $("#usersStatus").textContent = users.length + " user(s) found.";
        for (const user of users) {
          const button = document.createElement("button"); button.type = "button"; button.className = "directory-user";
          const name = document.createElement("b"); name.textContent = user.display_name;
          const email = document.createElement("small"); email.textContent = user.email;
          button.append(name, email);
          button.addEventListener("click", async () => {
            try {
              const conversation = await request("/conversations", { method: "POST", body: JSON.stringify({ kind: "direct", member_ids: [user.id] }) });
              $("#usersDialog").close(); await loadConversations(); await openConversation(conversation);
            } catch (error) { $("#usersStatus").textContent = error.message; }
          });
          results.append(button);
        }
      } catch (error) { $("#usersStatus").textContent = error.message; }
    }, 250);
  });

  async function enterChat() {
    authPanel.hidden = true; chatView.hidden = false; $("#logout").hidden = false; $("#switchAccount").hidden = false; $("#switchAccountTop").hidden = false; $("#waveAiOpen").hidden = false;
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
    $("#voiceCall").disabled = conversation.kind !== "direct";
    $("#videoCall").disabled = conversation.kind !== "direct";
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
      try { const data = JSON.parse(event.data); if (data.type === "message") renderMessage(data.message); else if (data.type?.startsWith("call_")) handleCallSignal(data); }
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

  function sendCallSignal(type, extra = {}) {
    if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type, call_id: callId, target_user_id: callPeerId, ...extra }));
  }
  async function preparePeer(media) {
    callPeer = new RTCPeerConnection({ iceServers: [{ urls: "stun:stun.l.google.com:19302" }] });
    callPeer.onicecandidate = (event) => {
      if (event.candidate) sendCallSignal("call_ice", { candidate: event.candidate.candidate, sdp_mid: event.candidate.sdpMid || "", sdp_mline_index: event.candidate.sdpMLineIndex ?? 0 });
    };
    callPeer.ontrack = (event) => { $("#remoteVideo").srcObject = event.streams[0]; $("#callStatus").textContent = "Connected"; };
    callPeer.onconnectionstatechange = () => {
      if (callPeer && ["failed", "disconnected"].includes(callPeer.connectionState)) $("#callStatus").textContent = "Connection interrupted. A TURN relay may be required on this network.";
    };
    localStream = await navigator.mediaDevices.getUserMedia({ audio: true, video: media === "video" });
    localStream.getTracks().forEach(track => callPeer.addTrack(track, localStream));
    $("#localVideo").srcObject = localStream;
    $("#localVideo").hidden = media !== "video";
    $("#remoteVideo").hidden = media !== "video";
    $("#callTitle").textContent = media === "video" ? "Video call" : "Voice call";
    $("#callDialog").showModal();
  }
  async function startCall(media) {
    if (!activeConversation || activeConversation.kind !== "direct" || !socket || socket.readyState !== WebSocket.OPEN) {
      connection.textContent = "Open a direct chat and wait for Live before calling."; return;
    }
    if (!navigator.mediaDevices?.getUserMedia || !window.RTCPeerConnection) {
      connection.textContent = "Calls need a supported browser and a secure HTTPS connection."; return;
    }
    try {
      const detail = await request("/conversations/" + encodeURIComponent(activeConversation.id));
      callPeerId = detail.members.find(member => member.id !== me.id)?.id;
      if (!callPeerId) throw new Error("The other member could not be found.");
      callId = crypto.randomUUID(); pendingIce = [];
      await preparePeer(media);
      const offer = await callPeer.createOffer(); await callPeer.setLocalDescription(offer);
      sendCallSignal("call_offer", { sdp: JSON.stringify(callPeer.localDescription), media });
      $("#callStatus").textContent = "Calling…";
    } catch (error) { endCall(false); connection.textContent = error.message || "Could not start call."; }
  }
  async function handleCallSignal(data) {
    if (data.from_user_id === me?.id || (data.target_user_id && data.target_user_id !== me?.id)) return;
    try {
      if (data.type === "call_offer") {
        if (callPeer) return;
        callPeerId = data.from_user_id; callId = data.call_id; pendingIce = [];
        await preparePeer(data.media === "video" ? "video" : "voice");
        await callPeer.setRemoteDescription(JSON.parse(data.sdp));
        for (const candidate of pendingIce) await callPeer.addIceCandidate(candidate);
        pendingIce = [];
        const answer = await callPeer.createAnswer(); await callPeer.setLocalDescription(answer);
        sendCallSignal("call_answer", { target_user_id: callPeerId, sdp: JSON.stringify(callPeer.localDescription) });
        $("#callStatus").textContent = "Answering…";
      } else if (data.call_id === callId && data.type === "call_answer" && callPeer) {
        await callPeer.setRemoteDescription(JSON.parse(data.sdp));
        for (const candidate of pendingIce) await callPeer.addIceCandidate(candidate);
        pendingIce = [];
        $("#callStatus").textContent = "Connecting…";
      } else if (data.call_id === callId && data.type === "call_ice") {
        const candidate = { candidate: data.candidate, sdpMid: data.sdp_mid || null, sdpMLineIndex: Number(data.sdp_mline_index || 0) };
        if (callPeer?.remoteDescription) await callPeer.addIceCandidate(candidate); else pendingIce.push(candidate);
      } else if (data.call_id === callId && data.type === "call_end") endCall(false);
    } catch (error) { $("#callStatus").textContent = "Call setup failed: " + (error.message || "unknown error"); }
  }
  function endCall(notify = true) {
    if (notify && callPeer) sendCallSignal("call_end");
    if (callPeer) { callPeer.ontrack = null; callPeer.close(); }
    if (localStream) localStream.getTracks().forEach(track => track.stop());
    callPeer = null; callPeerId = null; callId = null; localStream = null; pendingIce = [];
    $("#localVideo").srcObject = null; $("#remoteVideo").srcObject = null;
    if ($("#callDialog").open) $("#callDialog").close();
  }
  $("#voiceCall").addEventListener("click", () => startCall("voice"));
  $("#videoCall").addEventListener("click", () => startCall("video"));
  $("#hangupCall").addEventListener("click", () => endCall(true));


  const serverPermissions = ["view_channels","read_messages","send_messages","manage_channels","manage_roles","manage_members","manage_server","connect_voice","speak"];
  let selectedServer = null, selectedBot = null, workspaceAction = null;
  function openWorkspaceForm(title, label, placeholder, callback) {
    workspaceAction = callback;
    $("#simpleWorkspaceTitle").textContent = title;
    const field = document.createElement("input"); field.required = true; field.maxLength = 500; field.placeholder = placeholder || "";
    $("#simpleWorkspaceLabel").replaceChildren(document.createTextNode(label), field);
    $("#simpleWorkspaceError").textContent = "";
    $("#simpleWorkspaceDialog").showModal(); field.focus();
  }
  $("#cancelSimpleWorkspace").addEventListener("click", () => $("#simpleWorkspaceDialog").close());
  $("#simpleWorkspaceForm").addEventListener("submit", async event => {
    event.preventDefault();
    try { await workspaceAction?.($("#simpleWorkspaceLabel input").value.trim()); $("#simpleWorkspaceDialog").close(); }
    catch (error) { $("#simpleWorkspaceError").textContent = error.message; }
  });
  function responseList(value, key) {
    if (Array.isArray(value)) return value;
    if (value && Array.isArray(value[key])) return value[key];
    if (value && Array.isArray(value.items)) return value.items;
    return [];
  }
  async function showServers() {
    $("#serversDialog").showModal(); $("#serverList").replaceChildren(); $("#serverEmpty").hidden = false; $("#serverDetails").hidden = true;
    try {
      const result = await request("/servers");
      const servers = responseList(result, "servers");
      if (!servers.length) { const p=document.createElement("p"); p.className="workspace-hint"; p.textContent="No servers yet. Create one to start a community."; $("#serverList").append(p); }
      for (const server of servers) {
        if (!server || !server.id) continue;
        const b=document.createElement("button"); b.type="button"; b.className="workspace-item"; b.textContent=(server.name || "Unnamed server")+" · "+(server.member_count ?? 0)+" members";
        b.addEventListener("click",()=>loadServer(server.id)); $("#serverList").append(b);
      }
      const select=$("#botInstallServer"); select.replaceChildren();
      for (const server of servers) { if (!server || !server.id) continue; const option=document.createElement("option"); option.value=server.id; option.textContent=server.name || "Unnamed server"; select.append(option); }
    } catch(error) { const p=document.createElement("p"); p.className="workspace-hint"; p.textContent=error.message; $("#serverList").append(p); }
  }
  async function loadServer(id) {
    try {
      const [server,members]=await Promise.all([request("/servers/"+encodeURIComponent(id)),request("/servers/"+encodeURIComponent(id)+"/members")]);
      selectedServer=server;
      $("#serverEmpty").hidden=true; $("#serverDetails").hidden=false;
      $("#serverName").textContent=server.name; $("#serverDescription").textContent=server.description||"No description";
      const channels=$("#serverChannels"); channels.replaceChildren();
      for(const ch of server.channels){const item=document.createElement("div");item.className="workspace-item";item.textContent=(ch.kind==="voice"?"◖ ":"# ")+ch.name+(ch.topic?" — "+ch.topic:"");channels.append(item);}
      const memberList=$("#serverMembers");memberList.replaceChildren();
      for(const member of members){const item=document.createElement("div");item.className="workspace-item";item.textContent=member.nickname||member.display_name;memberList.append(item);}
      const roles=$("#serverRoles");roles.replaceChildren();
      for(const role of server.roles){const item=document.createElement("div");item.className="workspace-item";item.textContent=role.name+" · "+role.permissions.length+" permissions";roles.append(item);}
    } catch(error) { $("#serverEmpty").hidden=false; $("#serverEmpty").textContent=error.message; $("#serverDetails").hidden=true; }
  }
  $("#createServer").addEventListener("click",()=>openWorkspaceForm("Create server","Server name","My community",async name=>{
    const server=await request("/servers",{method:"POST",body:JSON.stringify({name,description:""})}); await showServers(); await loadServer(server.id);
  }));
  $("#editServer").addEventListener("click",()=>{if(!selectedServer)return;openWorkspaceForm("Edit server","New server name",selectedServer.name,async name=>{
    selectedServer=await request("/servers/"+encodeURIComponent(selectedServer.id),{method:"PATCH",body:JSON.stringify({name})});await showServers();await loadServer(selectedServer.id);
  });});
  $("#createChannel").addEventListener("click",()=>{if(!selectedServer)return;openWorkspaceForm("Add channel","Channel name","general-chat",async name=>{
    await request("/servers/"+encodeURIComponent(selectedServer.id)+"/channels",{method:"POST",body:JSON.stringify({name,kind:"text"})});await loadServer(selectedServer.id);
  });});
  $("#addServerMember").addEventListener("click",()=>{if(!selectedServer)return;openWorkspaceForm("Add server member","Existing ChatWave user email","member@example.com",async email=>{
    const member=await request("/users/search?email="+encodeURIComponent(email));
    await request("/servers/"+encodeURIComponent(selectedServer.id)+"/members/"+encodeURIComponent(member.id),{method:"POST"});
    await loadServer(selectedServer.id);
  });});
  $("#createRole").addEventListener("click",()=>{if(!selectedServer)return;openWorkspaceForm("Add role","Role name","Moderator",async name=>{
    await request("/servers/"+encodeURIComponent(selectedServer.id)+"/roles",{method:"POST",body:JSON.stringify({name,permissions:["view_channels","read_messages","send_messages"]})});await loadServer(selectedServer.id);
  });});
  async function showBots() {
    $("#botsDialog").showModal(); $("#botList").replaceChildren(); $("#botEmpty").hidden=false; $("#botDetails").hidden=true;
    try {
      const botResult=await request("/bot/list");
      const bots=responseList(botResult,"bots");
      if(!bots.length){const p=document.createElement("p");p.className="workspace-hint";p.textContent="No bots yet. Create one to get started.";$("#botList").append(p);}
      for(const bot of bots){if(!bot)continue;const b=document.createElement("button");b.type="button";b.className="workspace-item";b.textContent=bot.name || "Unnamed bot";b.addEventListener("click",()=>selectBot(bot));$("#botList").append(b);}
      const serverResult=await request("/servers");const servers=responseList(serverResult,"servers");const select=$("#botInstallServer");select.replaceChildren();
      for(const server of servers){if(!server || !server.id)continue;const o=document.createElement("option");o.value=server.id;o.textContent=server.name || "Unnamed server";select.append(o);}
    } catch(error){const p=document.createElement("p");p.className="workspace-hint";p.textContent=error.message;$("#botList").append(p);}
  }
  function selectBot(bot) {
    selectedBot={...bot,permissions:Array.isArray(bot.permissions)?bot.permissions:[]};bot=selectedBot;$("#botEmpty").hidden=true;$("#botDetails").hidden=false;
    $("#botName").textContent=bot.name;$("#botDescription").textContent=bot.description||"";
    $("#botEditName").value=bot.name;$("#botEditDescription").value=bot.description||"";
    const box=$("#botPermissions");box.replaceChildren();
    for(const permission of serverPermissions){const label=document.createElement("label");label.className="permission-option";const input=document.createElement("input");input.type="checkbox";input.value=permission;input.checked=bot.permissions.includes(permission);label.append(input,document.createTextNode(permission.replaceAll("_"," ")));box.append(label);}
    $("#botStatus").textContent="";
  }
  $("#createBot").addEventListener("click",()=>openWorkspaceForm("Create bot","Bot name","ChatWave helper",async name=>{
    const bot=await request("/bot/create",{method:"POST",body:JSON.stringify({name,description:""})});
    await showBots();selectBot(bot);$("#botStatus").textContent="Copy this bot token now. It is shown only once: "+bot.token;
  }));
  $("#saveBot").addEventListener("click",async()=>{if(!selectedBot)return;try{const updated=await request("/bot/edit?bot_id="+encodeURIComponent(selectedBot.id),{method:"PATCH",body:JSON.stringify({name:$("#botEditName").value.trim(),description:$("#botEditDescription").value.trim()})});selectedBot={...selectedBot,...updated};selectBot(selectedBot);$("#botStatus").textContent="Bot profile saved.";}catch(error){$("#botStatus").textContent=error.message;}});
  $("#saveBotPermissions").addEventListener("click",async()=>{if(!selectedBot)return;try{const permissions=[...$("#botPermissions").querySelectorAll("input:checked")].map(x=>x.value);const result=await request("/bot/add/"+encodeURIComponent(selectedBot.id)+"/permissions",{method:"PUT",body:JSON.stringify({permissions})});selectedBot.permissions=result.permissions;selectBot(selectedBot);$("#botStatus").textContent="Permissions saved.";}catch(error){$("#botStatus").textContent=error.message;}});
  $("#installBot").addEventListener("click",async()=>{if(!selectedBot)return;const serverId=$("#botInstallServer").value;if(!serverId){$("#botStatus").textContent="Create a server first.";return;}try{await request("/servers/"+encodeURIComponent(serverId)+"/bots/"+encodeURIComponent(selectedBot.id),{method:"POST"});$("#botStatus").textContent="Bot installed in the selected server.";}catch(error){$("#botStatus").textContent=error.message;}});
  $("#closeServers").addEventListener("click",()=>$("#serversDialog").close());
  $("#closeBots").addEventListener("click",()=>$("#botsDialog").close());
  $("#serversTab").addEventListener("click",showServers);$("#serversTabTop").addEventListener("click",showServers);
  $("#botsTab").addEventListener("click",showBots);$("#botsTabTop").addEventListener("click",showBots);
  $("#chatsTab").addEventListener("click",()=>{$("#serversDialog").close();$("#botsDialog").close();});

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
    try { me = await request("/users/me"); rememberAccount(me, token); await enterChat(); }
    catch (error) { logout(false); $("#authError").textContent = error.message; }
  })();
})();