const WS_URL = "ws://127.0.0.1:8000/ws/lobby";
const messages = document.querySelector("#messages");
const form = document.querySelector("#composer");
const input = document.querySelector("#messageInput");
const connection = document.querySelector("#connection");
let socket;
function addMessage(text, label = "ROOM") {
  messages.querySelector(".welcome-card")?.remove();
  const item = document.createElement("article"); item.className = "message";
  const meta = document.createElement("div"); meta.className = "meta"; meta.textContent = label;
  const body = document.createElement("div"); body.textContent = text;
  item.append(meta, body); messages.append(item); messages.scrollTop = messages.scrollHeight;
}
function connect() {
  socket = new WebSocket(WS_URL);
  socket.addEventListener("open", () => { connection.textContent = "Connected to local demo server"; });
  socket.addEventListener("message", event => {
    try { const data = JSON.parse(event.data); if (data.type === "message") addMessage(data.text); if (data.type === "system") connection.textContent = data.text; }
    catch { connection.textContent = "Received an unreadable server response"; }
  });
  socket.addEventListener("close", () => { connection.textContent = "Disconnected — refresh after starting the API"; });
  socket.addEventListener("error", () => { connection.textContent = "Can't reach API. Start FastAPI on port 8000."; });
}
form.addEventListener("submit", event => {
  event.preventDefault(); const text = input.value.trim(); if (!text) return;
  if (!socket || socket.readyState !== WebSocket.OPEN) { connection.textContent = "Not connected. Start the backend first."; return; }
  socket.send(JSON.stringify({text})); input.value = "";
});
connect();
