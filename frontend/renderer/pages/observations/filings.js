import { api } from "../../shared/api.js";

const symbols = text => [...new Set(text.toUpperCase().split(/[\s，,、;；]+/).filter(Boolean))];
const valid = /^(?:6\d{5}\.SH|[03]\d{5}\.SZ|(?:[48]\d{5}|920\d{3})\.BJ)$/;

export function filingFields() {
  return '<section class="filing-fields"><div class="card-head"><h2>上市公司公告</h2>' +
    '<button class="btn ghost" type="button" data-use-watch>读取观察清单</button></div>' +
    '<div class="form-grid"><label class="full">A 股代码<input name="filings" type="text" placeholder="002594.SZ，601398.SH" maxlength="180"></label>' +
    '<label>公告标题含任一词<input name="filing_keywords" type="text" maxlength="120" placeholder="中标，投资，董事"></label>' +
    '<label>每家公司最多下载<input type="number" name="filing_limit" min="1" max="10" value="5"></label></div>' +
    '<p class="hint">东方财富公开公告，按所选发布日期范围查询。可单独查代码，最多 6 家，每家检查最近 90 个标题。留空标题词表示不限。</p>' +
    '<p data-filing-message class="muted" role="status"></p></section>';
}

export function mountFilings(form, update) {
  const fields = form.elements;
  const button = form.querySelector("[data-use-watch]");
  const status = form.querySelector("[data-filing-message]");
  const codes = () => symbols(fields.filings.value);
  function validate() {
    const list = codes();
    const invalid = list.find(code => !valid.test(code));
    const error = list.length > 6 ? "一次最多查询 6 家"
      : invalid ? "请检查代码和交易所，例如 002594.SZ" : "";
    status.textContent = error || (list.length ? "已填写 "+list.length+" 家" : "");
    fields.filings.setCustomValidity(error);
    update();
  }
  fields.filings.addEventListener("input", validate);
  button.onclick = async () => {
    button.disabled = true;
    try {
      const { watches } = await api("/api/research/watchlist");
      const saved = watches.map(row => row.symbol).filter(Boolean);
      if (!saved.length) {status.textContent="研究看板中还没有绑定股票代码。";return;}
      const merged = [...new Set([...codes(), ...saved])];
      fields.filings.value = merged.slice(0,6).join("，");
      validate();
      if (merged.length > 6) status.textContent = "已按顺序填入前 6 家，其他代码可分批查询";
    } catch (error) {
      status.textContent = error.message;
    } finally { button.disabled = false; }
  };
  return {
    codes,
    query() {
      return codes().length ? {filings:codes(), filing_keywords:fields.filing_keywords.value.trim(),
        filing_limit:Number(fields.filing_limit.value)} : {};
    },
    restore(query) {
      fields.filings.value = (query.filings || []).join("，");
      fields.filing_keywords.value = query.filing_keywords || "";
      fields.filing_limit.value = query.filing_limit ?? 5;
      validate();
    },
  };
}
