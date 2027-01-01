// Fuyō's reader mode, run after Readability.js in the application's world, out of the page's reach
// (WebTab.read()). enter(look) finds the article in a copy of the page and shows it in the page's
// place; false: no article here. leave() puts the page back as it was, at the same place.
//
// The article is the page's word, never trusted: it is built anew, element by element, from the
// few kinds and attributes below. No script, style, frame, form or event handler gets through.
window.fuyoReader = window.fuyoReader || (function () {
    "use strict";
    const KINDS = new Set(("A ABBR B BLOCKQUOTE BR CAPTION CITE CODE DD DEL DFN DIV DL DT EM FIGCAPTION FIGURE H1 H2 H3 H4 H5 H6 HR I IMG INS "
        + "KBD LI MARK OL P PICTURE PRE Q RP RT RUBY S SAMP SECTION SMALL SPAN STRONG SUB SUP TABLE TBODY TD TFOOT TH THEAD TIME TR U UL VAR WBR").split(" "));
    const DROPPED = new Set(("SCRIPT STYLE NOSCRIPT TEMPLATE IFRAME FRAME OBJECT EMBED APPLET SVG MATH FORM INPUT BUTTON SELECT TEXTAREA LINK META BASE "
        + "AUDIO VIDEO CANVAS DIALOG SOURCE").split(" "));
    const ATTRIBUTES = ["alt", "colspan", "dir", "id", "lang", "rowspan", "start", "title"];
    const STYLE = `
        :host { all: initial !important; display: block !important; }
        main { box-sizing: border-box; max-width: 42em; margin: 0 auto; padding: 28px 20px 96px; line-height: 1.6;
               overflow-wrap: break-word; -webkit-text-size-adjust: none; }
        h1, h2, h3, h4, h5, h6 { line-height: 1.25; font-weight: normal; margin: 1.4em 0 .5em; }
        h1 { font-size: 1.6em; margin-top: 0; } h2 { font-size: 1.3em; } h3, h4, h5, h6 { font-size: 1.1em; }
        header { margin-bottom: 1.6em; } header p { opacity: .6; font-size: .85em; margin: .3em 0; }
        a { text-decoration: none; }
        img { max-width: 100%; height: auto; }
        figure { margin: 1.2em 0; } figcaption, caption { opacity: .6; font-size: .85em; }
        blockquote { margin: 1.2em 0; padding-left: 1em; border-left: 2px solid; }
        pre { overflow-x: auto; } pre, code, kbd, samp { font-family: monospace; font-size: .9em; }
        table { display: block; overflow-x: auto; border-collapse: collapse; }
        td, th { padding: .3em .6em; border: 1px solid #8888; text-align: start; }
        hr { border: 0; border-top: 1px solid #8888; }`;
    let shown = null; // { host, root, back }

    function address(value, schemes) {
        try {
            const u = new URL(value, document.baseURI);
            return schemes.includes(u.protocol) ? u.href : "";
        } catch (e) {
            return "";
        }
    }
    function copy(from, into) {
        for (const node of from.childNodes) {
            if (node.nodeType === Node.TEXT_NODE) {
                into.append(node.data);
                continue;
            }
            const kind = node.nodeType === Node.ELEMENT_NODE ? node.nodeName.toUpperCase() : "";
            if (kind === "" || DROPPED.has(kind))
                continue;
            if (!KINDS.has(kind)) { // unknown: its words stay
                copy(node, into);
                continue;
            }
            const element = document.createElement(kind);
            for (const name of ATTRIBUTES)
                if (node.hasAttribute(name))
                    element.setAttribute(name, node.getAttribute(name));
            if (kind === "A" && node.hasAttribute("href")) {
                const href = address(node.getAttribute("href"), ["http:", "https:", "mailto:", "tel:"]);
                if (href !== "")
                    element.setAttribute("href", href);
            } else if (kind === "IMG") {
                const src = address(node.getAttribute("src") || "", ["http:", "https:", "data:", "blob:"]);
                if (src === "")
                    continue;
                element.setAttribute("src", src);
                element.setAttribute("loading", "lazy");
            }
            copy(node, element);
            into.append(element);
        }
    }
    // A style of the page's own element, kept to be put back.
    function force(back, element, name, value) {
        const old = element.style.getPropertyValue(name), weight = element.style.getPropertyPriority(name);
        back.push(function () { element.style.setProperty(name, old, weight); });
        element.style.setProperty(name, value, "important");
    }
    function line(into, kind, text) {
        if (!text)
            return;
        const element = document.createElement(kind);
        element.textContent = text;
        into.append(element);
    }

    function enter(look) {
        if (shown)
            return true;
        let article = null;
        try {
            article = new Readability(document.cloneNode(true), { serializer: function (e) { return e; } }).parse(); // eslint-disable-line no-undef
        } catch (e) {
            console.warn("reader:", e.message);
        }
        if (!article || !document.body || article.textContent.trim().length < 200)
            return false;

        const host = document.createElement("fuyo-reader");
        const root = host.attachShadow({ mode: "closed" });
        const sheet = new CSSStyleSheet();
        sheet.replaceSync(STYLE); // a sheet made here: a site's rules against inline styles do not touch it
        root.adoptedStyleSheets = [sheet];
        const main = document.createElement("main");
        main.dir = article.dir || "auto";
        if (article.lang)
            main.lang = article.lang;
        main.style.fontFamily = JSON.stringify(look.font) + ", sans-serif";
        main.style.fontSize = "18px";
        main.style.color = look.colour;
        const links = new CSSStyleSheet();
        links.insertRule("a, blockquote { color: " + look.link + "; }");
        links.insertRule("blockquote { border-color: " + look.link + "; }");
        root.adoptedStyleSheets.push(links);
        const header = document.createElement("header");
        line(header, "h1", article.title);
        line(header, "p", [article.byline, article.siteName || location.hostname].filter(Boolean).join(" · "));
        main.append(header);
        copy(article.content, main);
        root.append(main);
        // A footnote: its place in the article, not in the page behind.
        root.addEventListener("click", function (e) {
            const a = e.target.closest("a[href]");
            if (!a || a.href.split("#")[0] !== location.href.split("#")[0] || !a.hash)
                return;
            e.preventDefault();
            let to = null;
            try {
                to = root.getElementById(decodeURIComponent(a.hash.slice(1)));
            } catch (x) { /* not an id */ }
            if (to)
                to.scrollIntoView();
        });

        const page = document.documentElement, back = [], x = scrollX, y = scrollY;
        force(back, document.body, "display", "none");
        for (const [name, value] of [["background", look.background], ["overflow", "auto"], ["height", "auto"], ["position", "static"]])
            force(back, page, name, value);
        back.push(function () { scrollTo({ left: x, top: y, behavior: "instant" }); });
        page.append(host);
        scrollTo({ left: 0, top: 0, behavior: "instant" });
        shown = { host, root, back };
        return true;
    }
    function leave() {
        if (!shown)
            return;
        shown.host.remove();
        shown.back.forEach(function (put) { put(); });
        shown = null;
    }
    return { enter, leave, get root() { return shown && shown.root; } };
})();
