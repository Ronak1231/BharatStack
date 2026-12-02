// Edit after deploying the API. Uses local origin automatically during localhost dev.
var isLocal = location.hostname === "localhost" || location.hostname === "127.0.0.1";
window.BIZBOT_API = isLocal ? "" : "https://hackathonbharatstack.onrender.com";
window.BIZBOT_WIDGET_URL = location.origin + "/widget.js";
