// LMU Broadcasting - shared helpers for web overlays
async function request(path) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 3000);
    try {
        const res = await fetch(path, {cache: "no-store", signal: controller.signal});
        if (!res.ok) return null;
        return path.startsWith("/api/") ? await res.json() : await res.text();
    } catch (e) {
        return null;
    } finally {
        clearTimeout(timeout);
    }
}

async function api(path) {
    return request(`/api/${path}`);
}

// Schedule the next poll only after the current one finishes.
function poll(tick, interval) {
    async function run() {
        const started = performance.now();
        try {
            await tick();
        } catch (error) {
            console.warn("Overlay update failed", error);
        } finally {
            setTimeout(run, Math.max(100, interval - (performance.now() - started)));
        }
    }
    run();
}

function setText(id, value) {
    const el = document.getElementById(id);
    const text = String(value == null ? "" : value);
    if (el && el.textContent !== text) el.textContent = text;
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

const CLASS_SHORT = { "HYPERCAR": "HYPER", "HYPERCAR_ELMS": "HYPER", "LMP2_ELMS": "LMP2" };
function clsShort(cls) {
    const key = (cls || "?").toUpperCase();
    return CLASS_SHORT[key] || key.slice(0, 5);
}

function patch(selector, html) {
    const el = document.getElementById(selector);
    if (el && el.innerHTML !== html) el.innerHTML = html;
}

// Risan Apps - modo piloto: el overlay se oculta con un fundido suave.
(function () {
    if (typeof document === "undefined" || typeof location === "undefined") return;  // fuera del navegador (pruebas)
    if (location.pathname === "/" || location.pathname.endsWith("/index.html")) return;
    const root = document.documentElement;
    root.style.transition = "opacity 0.6s ease";
    let boot = null;
    async function check() {
        const state = await request("/api/hidden");
        // Si el programa se ha reiniciado o actualizado, se recarga la pagina sola
        // (OBS no lo hace y se quedaba con la version vieja).
        if (state && state.boot) {
            if (boot && state.boot !== boot) { location.reload(); return; }
            boot = state.boot;
        }
        root.style.opacity = state && state.hidden ? "0" : "";
        setTimeout(check, 2000);
    }
    check();
})();
