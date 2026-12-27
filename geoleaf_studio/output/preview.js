// SPDX-License-Identifier: GPL-2.0-or-later
/**
 * The link between the page of the preview and the plugin in QGIS.
 *
 * Loaded before anything else, so that no failure is missed. It tells the plugin what goes wrong,
 * and loads the page again, where the visitor was, when the profile has been written again.
 */
(function () {
    "use strict";

    const EVERY_MS = 1000;
    const MOST = 40;
    const LONGEST = 500;
    const PLACE = "geoleaf-studio-place";
    const FAILURES = [
        "geoleaf:boot:failed",
        "geoleaf:boot:aborted",
        "geoleaf:profile:failed",
        "geoleaf:module:failed",
        "geoleaf:plugin:failed",
    ];
    const here = new URL(".", document.baseURI).href;
    const told = new Set();
    let turn = null;

    function send(message) {
        fetch("report", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ turn, ...message }),
        }).catch(() => {});
    }

    function words(value) {
        if (typeof value === "string") return value;
        if (value instanceof Error) return value.message;
        if (value && typeof value === "object") {
            const said = value.message ?? value.reason ?? value.error;
            if (said !== undefined && said !== value) return words(said);
            try {
                return JSON.stringify(value) ?? "";
            } catch {
                return "";
            }
        }
        return String(value ?? "");
    }

    function tell(...values) {
        const text = values.map(words).filter(Boolean).join(" ").replaceAll(here, "");
        const short = text.slice(0, LONGEST);
        if (!short || told.has(short) || told.size >= MOST) return;
        told.add(short);
        send({ kind: "problem", text: short });
    }

    const log = console.error;
    console.error = function (...values) {
        tell(...values);
        log.apply(console, values);
    };
    window.addEventListener(
        "error",
        (event) => {
            const file = event.target?.src ?? event.target?.href;
            tell(event.message ?? (file ? `${file} ?` : ""));
        },
        true
    );
    window.addEventListener("unhandledrejection", (event) => tell(event.reason));
    document.addEventListener("securitypolicyviolation", (event) =>
        tell(`${event.violatedDirective}: ${event.blockedURI}`)
    );
    for (const name of FAILURES) {
        document.addEventListener(name, (event) => tell(name, event.detail));
    }

    /** The map of MapLibre, once it is there. */
    function map() {
        return window.GeoLeaf?.Core?.getMap?.()?.getNativeMap?.();
    }

    function keepPlace() {
        const drawn = map();
        if (!drawn) return;
        const { lng, lat } = drawn.getCenter();
        const place = { lng, lat, zoom: drawn.getZoom() };
        sessionStorage.setItem(PLACE, JSON.stringify(place));
    }

    function takePlace() {
        const kept = sessionStorage.getItem(PLACE);
        sessionStorage.removeItem(PLACE);
        if (!kept) return;
        const { lng, lat, zoom } = JSON.parse(kept);
        map()?.jumpTo({ center: [lng, lat], zoom });
    }

    document.addEventListener(
        "geoleaf:app:ready",
        () => {
            takePlace();
            send({ kind: "ready" });
        },
        { once: true }
    );

    async function look() {
        try {
            const answer = await fetch("state", { cache: "no-store" });
            const state = await answer.json();
            if (turn === null) turn = state.turn;
            if (state.turn !== turn) {
                keepPlace();
                location.reload();
                return;
            }
        } catch {
            // The preview is closed, or QGIS is: the page stays as it is.
        }
        setTimeout(look, EVERY_MS);
    }
    look();
})();
