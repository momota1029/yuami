// Evaluated by the Rust integration test inside the disposable page.
async test => {
    const control = id => document.querySelector('[data-id="' + id + '"]');
    const select = name => [...document.querySelectorAll('nav button')].find(b => b.textContent === name).click();
    function equal(actual, expected) {
        if (actual !== expected) throw Error(JSON.stringify({actual,expected}));
    }
    async function wait(condition) {
        const end = performance.now() + 20000;
        while (!condition()) {
            if (performance.now() > end) throw Error("Timed out: " + condition + " " + document.querySelector("aside").textContent);
            await new Promise(r => setTimeout(r, 20));
        }
    }
    const value = (key, text) => equal(control(key).value, text);
    const text = (key, text) => equal(control(key).textContent, text);
    const settled = () => wait(() => !document.querySelector("[role=status]").textContent);
    const click = async id => {
        const target = control(id);
        equal(target.disabled, false);
        target.click();
        await settled();
    };
    const fill = (id, val, composing=false) => {
        const target = control(id);
        equal(target.readOnly, false);
        target.focus();
        target.value = val;
        target.dispatchEvent(new InputEvent("input", {bubbles:true, isComposing:composing}));
    };
    const alert = () => document.querySelector("[role=alert]").textContent;
    const result = "3 件中 2 件\n合計 113 ms";
    const flight = () => performance.getEntriesByType("resource").filter(item => item.name.startsWith("file:")).length;
    switch (test) {
    case "proofreading":
        equal(control("typo_sub"), null);
        await click("typo_add");
        await click("style_add");
        text("text_sum", "小計　2 件");
        text("figures_sum", "小計　0 件");
        await click("number_add");
        text("latest", "直近の変更　図番号　0 → 1 件");
        await click("typo_sub");
        text("typo_value", "誤字　0 件");
        equal(control("typo_sub"), null);
        text("text_sum", "小計　1 件");
        text("figures_sum", "小計　1 件");
        text("latest", "直近の変更　誤字　1 → 0 件");
        equal(alert(), "");
        break;
    case "components":
        await click("a_add");
        await click("toggle_a");
        equal(control("a_add"), null);
        equal(control("a_value"), null);
        await click("b_sub");
        await click("toggle_a");
        text("a_value", "1");
        text("b_value", "-1");
        equal(alert(), "");
        break;
    case "counters":
        text("a_value", "0");
        text("b_value", "0");
        await click("a_add");
        await click("a_add");
        await click("b_sub");
        text("a_value", "2");
        text("b_value", "-1");
        equal(alert(), "");
        break;
    case "book":
        equal(alert(), "");
        select("章一覧");
        equal(flight(), 0);
        select("作業");
        await click("add");
        await click("add");
        value("outline", "第1章\n第2章");
        text("status", "追加　第2章");
        const original = control("manuscript");
        const body = "物語\n\n</textarea><b>猫と鳥</b> 💡";
        fill("manuscript", body);
        original.setSelectionRange(2, 5);
        await settled();
        text("status", "原稿を編集");
        equal(original.isConnected, true);
        equal(original.selectionStart, 2);
        equal(original.selectionEnd, 5);
        const outline = control("outline");
        outline.dispatchEvent(new CompositionEvent("compositionstart"));
        fill("outline", "た", true);
        await new Promise(r => setTimeout(r, 160));
        text("status", "原稿を編集");
        outline.value = "旅\n橋の上";
        outline.dispatchEvent(new CompositionEvent("compositionend"));
        select("章一覧");
        await settled();
        text("chapters-list", "旅\n橋の上");
        equal(control("chapters-list").checkVisibility(), true);
        value("manuscript", body);
        equal(document.querySelector("#screen b"), null);
        break;
    case "studio":
        await click("remove");
        equal(alert().includes("校正待ちの項目はありません"), true);
        text("count", "0 件");
        await click("add");
        text("count", "1 件");
        equal(alert(), "");
        fill("memo", "脚注");
        await settled();
        await click("remove");
        value("memo", "脚注");
        text("count", "0 件");
        break;
    case "latency":
        text("result", result);
        fill("minimum", "bad");
        const discard = document.querySelector("#discard");
        await wait(() => discard.checkVisibility());
        value("minimum", "bad");
        equal(alert().includes("0 以上の整数"), true);
        discard.click();
        value("minimum", "30");
        text("result", result);
        fill("minimum", "50");
        await settled();
        text("result", "3 件中 1 件\n合計 72 ms");
        fill("minimum", "050");
        await settled();
        value("minimum", "50");
        fill("log", "GET /api/猫 took 68 ms\nGET /api/a took 155 ms extra\nGET /api/items took invalid ms");
        await settled();
        text("result", "1 件中 1 件\n合計 68 ms");
        await click("clear");
        text("result", "0 件中 0 件\n合計 0 ms");
        await click("example");
        text("result", "3 件中 1 件\n合計 72 ms");
        break;
    case "variance":
        for (const n of [100, 2, 10, 1000]) {
            await click("n"+n);
            text("unit", "n = " + n + "　Var(X₁) = 1/" + (n+1));
            text("scaled", "Var(√n X₁) = " + n + "/" + (n+1));
        }
        break;
    case "reload":
        value("outline", "");
        value("manuscript", "");
        break;
    case "first":
        fill("minimum", "40");
        break;
    case "newer":
        fill("minimum", "70");
        fill("log", "GET /api/a took 47 ms\nGET /api/b took 95 ms");
        break;
    case "drain":
        await settled();
        value("minimum", "70");
        text("result", "2 件中 1 件\n合計 95 ms");
        break;
    case "same-runtime":
        await click("add");
        value("outline", "第1章");
        break;
    case "retry":
        fill("minimum", "50");
        await wait(() => document.querySelector("button.retry"));
        text("result", result);
        document.querySelector("button.retry").click();
        await settled();
        text("result", "3 件中 1 件\n合計 72 ms");
        break;
    default: throw Error(test);
    }
    return true;
}
