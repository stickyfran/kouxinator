/**
 * PronteraTheme — Navigation Bridge
 *
 * Sincroniza comportamiento de navegación entre las pills
 * del catálogo (SPA) y las páginas estáticas (navegación real).
 * En páginas estáticas, las pills son links <a> normales.
 * Agrega visual feedback y active state management.
 */
(function() {
    'use strict';

    const pills = document.querySelectorAll('#cb-categories .cb-cat-pill');
    if (!pills.length) return;

    // Scroll horizontal de pills para mostrar la activa
    const activePill = document.querySelector('#cb-categories .cb-cat-pill.active');
    if (activePill) {
        const nav = document.getElementById('cb-categories');
        if (nav) {
            requestAnimationFrame(() => {
                const navRect = nav.getBoundingClientRect();
                const pillRect = activePill.getBoundingClientRect();
                const scrollLeft = pillRect.left - navRect.left - (navRect.width / 2) + (pillRect.width / 2);
                nav.scrollBy({ left: scrollLeft, behavior: 'smooth' });
            });
        }
    }

    // Preload de páginas con prefetch (performance optimization)
    pills.forEach(pill => {
        if (pill.tagName === 'A' && pill.href) {
            const link = document.createElement('link');
            link.rel = 'prefetch';
            link.href = pill.href;
            document.head.appendChild(link);
        }
    });
})();
