/* ===== التحكم في الثيم (فاتح/داكن) ===== */

function applyTheme(theme) {
    if (theme === 'dark') {
        document.documentElement.classList.add('dark');
    } else {
        document.documentElement.classList.remove('dark');
    }
}

async function toggleTheme() {
    const isDark = document.documentElement.classList.contains('dark');
    const next = isDark ? 'light' : 'dark';
    applyTheme(next);
    localStorage.setItem('theme', next);
    try {
        await fetch('/settings/theme', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ theme: next })
        });
    } catch (e) {
        // تجاهل أخطاء الشبكة
    }
}

(function init() {
    const stored = localStorage.getItem('theme');
    const serverTheme = document.documentElement.getAttribute('data-theme') || 'light';
    applyTheme(stored || serverTheme);
})();
