// LMU Broadcasting - shared helpers for web overlays
async function api(path) {
    try {
        const res = await fetch(`/api/${path}?_=${Date.now()}`);
        if (!res.ok) return null;
        return await res.json();
    } catch (e) {
        return null;
    }
}

function esc(str) {
    return String(str == null ? "" : str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

function fmtElapsed(sec) {
    sec = Math.max(0, Number(sec) || 0);
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = Math.floor(sec % 60);
    const pad = (n) => String(n).padStart(2, '0');
    return `${pad(h)}:${pad(m)}:${pad(s)}`;
}

function fmtRemaining(sec) {
    if (!(Number(sec) > 0)) return "---";
    return fmtElapsed(sec);
}

const CLASS_ORDER = ["Hypercar", "LMP2_ELMS", "LMP2", "LMP3", "GT3", "GTE"];
const CLASS_COLORS = {
    "HYPERCAR": "#ec4899", "HYPERCAR_ELMS": "#ec4899",
    "LMP2_ELMS": "#34a853", "LMP2": "#34a853",
    "LMP3": "#fb923c", "GTE": "#f97316", "GT3": "#00bfff",
};

function clsColor(cls) {
    const key = (cls || "").toUpperCase();
    return CLASS_COLORS[key] || "#666666";
}

function clsShort(cls) {
    return (cls || "?").slice(0, 6).toUpperCase();
}

function patch(selector, html) {
    const el = document.getElementById(selector);
    if (el && el.innerHTML !== html) el.innerHTML = html;
}