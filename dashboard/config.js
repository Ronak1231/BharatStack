// Edit after deploying the API. Uses local origin automatically during localhost dev.
var isLocal = location.hostname === "localhost" || location.hostname === "127.0.0.1";
window.BIZBOT_API = isLocal ? "" : "https://web-chatbot-ipyv.onrender.com";
window.BIZBOT_WIDGET_URL = isLocal ? (location.origin + "/widget.js") : "https://web-chat-bot-pearl.vercel.app/widget.js";
