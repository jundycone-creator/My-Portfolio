/* PORTFOLIO - visual motion only. Does not touch your chatbot, search,
   lightbox or resume code, so it is safe to load alongside junds_script.js. */
(() => {
    "use strict";

    const root = document.documentElement;
    const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const canHover = matchMedia("(hover: hover) and (pointer: fine)").matches;

    root.classList.add("js");

    // Header gets denser once the page scrolls
    const header = document.querySelector(".header");
    const updateHeader = () => {
        if (header) header.classList.toggle("is-scrolled", window.scrollY > 24);
    };
    updateHeader();
    window.addEventListener("scroll", updateHeader, { passive: true });

    // Highlight the nav button for the section currently in view
    const navButtons = document.querySelectorAll(".navbar button[data-target]");
    const sections = [...navButtons]
        .map((button) => document.getElementById(button.dataset.target))
        .filter(Boolean);

    if ("IntersectionObserver" in window && sections.length) {
        const spy = new IntersectionObserver(
            (entries) => {
                entries.forEach((entry) => {
                    if (!entry.isIntersecting) return;
                    navButtons.forEach((button) => {
                        button.classList.toggle(
                            "is-current",
                            button.dataset.target === entry.target.id
                        );
                    });
                });
            },
            { rootMargin: "-35% 0px -55% 0px" }
        );
        sections.forEach((section) => spy.observe(section));
    }

    // Sections slide in as they scroll into view
    if (!reduceMotion && "IntersectionObserver" in window) {
        const targets = document.querySelectorAll(
            ".content-section, .experience, .skills"
        );

        targets.forEach((el) => el.classList.add("pf-reveal"));

        const reveal = new IntersectionObserver(
            (entries) => {
                entries.forEach((entry) => {
                    if (!entry.isIntersecting) return;
                    entry.target.classList.add("in");
                    reveal.unobserve(entry.target);
                });
            },
            { threshold: 0.08 }
        );

        targets.forEach((el) => reveal.observe(el));
    }

    if (reduceMotion || !canHover) return;

    // 3D tilt + moving light on cards and the profile picture
    const tiltTargets = document.querySelectorAll(
        ".picture-container, .skill-card, .category-btn, .hobby-card, .contact-item"
    );

    tiltTargets.forEach((el) => {
        const strength = el.classList.contains("picture-container") ? 9 : 12;

        el.addEventListener("pointermove", (event) => {
            const rect = el.getBoundingClientRect();
            const x = (event.clientX - rect.left) / rect.width;
            const y = (event.clientY - rect.top) / rect.height;

            el.style.setProperty("--ry", ((x - 0.5) * strength).toFixed(2) + "deg");
            el.style.setProperty("--rx", ((0.5 - y) * strength).toFixed(2) + "deg");
            el.style.setProperty("--mx", (x * 100).toFixed(1) + "%");
            el.style.setProperty("--my", (y * 100).toFixed(1) + "%");
        });

        el.addEventListener("pointerleave", () => {
            el.style.setProperty("--rx", "0deg");
            el.style.setProperty("--ry", "0deg");
        });
    });

    // Hero orbs drift slightly with the pointer
    const home = document.querySelector(".home");

    if (home) {
        home.addEventListener("pointermove", (event) => {
            const rect = home.getBoundingClientRect();
            home.style.setProperty("--px", (((event.clientX - rect.left) / rect.width) - 0.5).toFixed(3));
            home.style.setProperty("--py", (((event.clientY - rect.top) / rect.height) - 0.5).toFixed(3));
        });
    }
})();
