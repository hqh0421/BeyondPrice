"""Bounded public-market entity resolution for the research composer."""
import re
import unicodedata
from collections.abc import Mapping

_CODE = r"[03689]\d{5}"
_FULL = re.compile(rf"{_CODE}\.(?:SH|SZ)")
_TOKEN = re.compile(rf"(?<![\w.])(?:{_CODE}(?:\.(?:SH|SZ))?)(?![A-Z0-9.]|年|元|股)", re.ASCII)
_BTC = re.compile(r"(?<![A-Z0-9])BTC(?:[-/]?USDT)?(?![A-Z0-9/\-])|比特币")
_SPLIT = re.compile(r"(?:以及|和|与|跟|对比|比较|、|[,;。!?：:\n])")
_STRIP = re.compile(r"^(?:(?:请问|请|麻烦|帮我|给我|我想|想知道|查一下|查查|看看|看一下|分析一下|分析|研究一下|研究|对比|比较|关于)\s*)+")
_TOP = re.compile(r"的?(?:最新|当前|目前|现在|今天|今日|昨[日天]|近期|最近|实时|现价|股价|收盘价|报价|价格|行情|估值|性价比|财报|年报|季报|公告|基本面|市盈率|市净率|现金流|营收|利润|业绩|值不值得|值得|走势|涨跌|成交量|如何|怎样|怎么样|多少钱|多少|有何|有什么|哪个|哪家|谁)")
_NAME = re.compile(r"(?:\*?ST)?[\u3400-\u9fff][\u3400-\u9fffA-Z0-9]{1,11}")
_EDU = re.compile(r"^(?:请问|请|帮我)?\s*(?:什么是|何谓|解释|科普|如何理解|怎么看|怎么理解|怎么计算|如何计算|如何看|怎么读|如何读|教我|(?:市盈率|现金流|波动率|估值|ROE|PE)(?:是)?什么意思)")
_CONCEPT = re.compile(r"(?:市盈率|市净率|现金流|波动率|自由现金流|估值方法|动态估值|复权|分红|股息率|净资产收益率|ROE|毛利率|净利润|财报|资产负债|换手率|成交量|市值|折现|风险溢价|回撤|复利|护城河|指数基金|PE\b)")
_CONTEXT = re.compile(r"^(?:(?:这只|那只|这家|那家)(?:股票|公司)?|该(?:股|公司|标的)|这个标的|它|上述(?:公司|标的)?)(?:的|$|[？?。,.，]|最新|今天|现在|怎么样|如何|有没有|有|股价|估值|财报|现金流)|^(?:那|再|接着|顺便)?(?:看一下|看看)?(?:最新(?:成交价|股价|价格|价|行情|报价)|现价|当前价|股价|报价|估值|财报|现金流|有什么风险|有性价比)(?:[的啊呢吗，。？?！!]|多少|如何|怎样|怎么样|值得|是不是|怎么看|$)")
_GENERIC = {"股票", "股价", "公司", "基金", "指数", "大盘", "行情", "市场", "自选股", "自选", "标的", "风险", "利润", "美元", "人民币", "性价比", "这家公司", "这只股票", "那只股票", "那家公司", "上述公司", "该公司", "为什么", "是否", "有没有", "谁更好", "分别"}


def _norm(value):
    return unicodedata.normalize("NFKC", value).strip().upper()


def _clean(text):
    return _STRIP.sub("", text.strip(' \t"“”‘’《》')).strip(' \t"“”‘’《》')


def _terms(text):
    explicit = [(m.start(), "code", m.group()) for m in _TOKEN.finditer(text)]
    explicit += [(m.start(), "btc", "BTC-USDT") for m in _BTC.finditer(text)]
    return [(kind, value) for _, kind, value in sorted(explicit)]


def _name(text, allow_bare):
    text = _clean(text)
    if _CONTEXT.match(text):
        return None
    match = _TOP.search(text)
    if match is not None:
        text = text[:match.start()].rstrip(' 的"“”《》')
    elif not allow_bare:
        return None
    if text in _GENERIC or text.startswith(("为什么", "怎么", "是否", "有没有", "能不能", "这个", "这只", "这个", "那个")):
        return None
    return text if _NAME.fullmatch(text) else None


def _matches(reply, fragment, code):
    if (not isinstance(reply, Mapping) or reply.get("synthetic") is not False
            or reply.get("market") != "CN_A" or not isinstance(reply.get("items"), list)):
        return [], False
    rows = reply["items"]
    exact = {}
    for row in rows[:100]:
        if not isinstance(row, Mapping):
            continue
        symbol, name = row.get("symbol"), row.get("name")
        if not isinstance(symbol, str) or not isinstance(name, str) or not name.strip() or len(name) > 64:
            continue
        symbol = _norm(symbol)
        if _FULL.fullmatch(symbol) and (symbol[:6] if code else _norm(name)) == fragment:
            exact.setdefault(symbol, {"symbol": symbol, "name": name})
    return list(exact.values()), reply.get("possibly_more") is True or len(rows) > 100


def resolve_intent(question, hint, lookup):
    """Resolve exact public names; never submit the full research question."""
    missing = {"status": "unresolved", "intent": "market"}
    if not isinstance(question, str) or not question.strip() or len(question) > 8000:
        return missing
    text = _norm(question)
    short_request = False
    if not _terms(text) and (prefix := _EDU.match(text)):
        tail = text[prefix.end():]
        if not tail or _CONCEPT.search(tail) or _CONCEPT.search(prefix.group()):
            if not re.search(r"(?:的|这家|那家|该公司|这只|那只)", tail):
                return {"status": "education", "intent": "education"}
        if prefix.group().endswith(("怎么看", "如何看")):
            text = tail
            short_request = True
    parts = _SPLIT.split(text)
    bare = bool(re.search(r"和|与|以及|对比|比较|、", text)
                or re.match(r"^(?:查一下|查查|看看|看一下|分析一下|分析|研究一下)", text)
                or short_request)
    entities = []
    for part in parts:
        terms = _terms(part)
        if terms:
            entities.extend(terms)
        else:
            name = _name(part, bare)
            if name:
                entities.append(("name", name))
    entities = list(dict.fromkeys(entities))
    if len(entities) > 3 or sum(k == "name" or (k == "code" and "." not in v) for k, v in entities) > 2:
        return {"status": "ambiguous", "intent": "market", "reason": "asset_limit"}
    found = {}
    for kind, value in entities:
        if kind == "btc":
            found.setdefault(value, {"symbol": value, "name": "比特币"})
        elif kind == "code" and "." in value:
            found.setdefault(value, {"symbol": value})
        else:
            try:
                candidates, incomplete = _matches(lookup(value), value, kind == "code")
            except (RuntimeError, ValueError, OSError):
                return missing
            if len(candidates) > 1 or (candidates and incomplete):
                return {"status": "ambiguous", "intent": "market", "candidates": candidates[:6]}
            if not candidates:
                return missing
            found[candidates[0]["symbol"]] = candidates[0]
    if not found:
        if not isinstance(hint, str) or not _CONTEXT.match(_clean(text)):
            return missing
        hint = _norm(hint)
        if hint == "BTC/USDT":
            hint = "BTC-USDT"
        if not (_FULL.fullmatch(hint) or hint == "BTC-USDT"):
            return missing
        found[hint] = {"symbol": hint}
    primary = next(iter(found.values()))
    return {"status": "resolved", "intent": "market", **primary,
            "symbols": list(found), "candidates": list(found.values())}


_EXPLICIT_US = re.compile(
    r"(?<![A-Z0-9])(?:\$|(?:NASDAQ|NYSE|AMEX|US)\s*[:：]\s*|美股\s+)"
    r"([A-Z][A-Z0-9]{0,7}(?:[.-][A-Z0-9]{1,4})?)(?![A-Z0-9.-])"
)
_US_ALIASES = {
    "英伟达": "NVDA", "NVIDIA": "NVDA", "苹果公司": "AAPL", "微软": "MSFT",
    "特斯拉": "TSLA", "亚马逊": "AMZN", "博通": "AVGO",
}
_US_CODES = frozenset(_US_ALIASES.values()) | {"AMD", "GOOG", "GOOGL", "META", "AVGO", "BRK.B"}
_US_CODE = re.compile(r"(?<![A-Z0-9.-])(" + "|".join(map(re.escape, sorted(_US_CODES))) + r")(?![A-Z0-9.-])")
_MACRO_REPORT = re.compile(r"宏观|通胀|货币政策|美国就业|美债|汇率|通胀率|利率|INFLATION|YIELDS|MONETARY POLICY")


def report_scope(question, hint=None, *, allow_macro=True):
    """Resolve explicitly named US instruments and unscoped macro research."""
    if not isinstance(question, str) or not question.strip() or len(question) > 500:
        return None
    text = _norm(question)
    known = set(_EXPLICIT_US.findall(text)) | set(_US_CODE.findall(text))
    for alias, symbol in _US_ALIASES.items():
        if re.search(r"(?<![A-Z0-9])"+re.escape(alias)+r"(?![A-Z0-9])", text):
            known.add(symbol)
    if "苹果" in text and any(marker in text for marker in ("财报", "年报", "季报", "10-K", "10-Q", "股价", "经营现金流")):
        known.add("AAPL")
    if known:
        if len(known) != 1 or _terms(text) or any(name in text for name in _A_REPORT_ALIASES):
            return {"status": "ambiguous", "reason": "report_asset_limit"}
        return {"status": "us_report", "symbol": known.pop()}
    if isinstance(hint, str) and hint != "GLOBAL" and re.fullmatch(r"[A-Z][A-Z0-9]{0,7}(?:[.-][A-Z0-9]{1,4})?", hint):
        if not _terms(text) and _CONTEXT.match(_clean(text)):
            return {"status": "us_report", "symbol": hint}
    if allow_macro and not _terms(text) and _MACRO_REPORT.search(text):
        return {"status": "macro_report", "symbol": "GLOBAL"}
    return None


_A_REPORT_ALIASES = {"宁德时代": "300750.SZ", "贵州茅台": "600519.SH", "招商银行": "600036.SH"}


def known_ashare_report(question):
    if not isinstance(question, str):
        return None
    aliases = {symbol: name for name, symbol in _A_REPORT_ALIASES.items() if name in question}
    found = {value for kind, value in _terms(_norm(question)) if kind in ("code", "btc")}
    if len(aliases) != 1 or found:
        return None
    symbol, name = next(iter(aliases.items()))
    issuer_suffix = ("股份", "控股", "集团", "银行", "证券", "公司")
    other_parts = (part.strip() for part in _SPLIT.split(question) if name not in part)
    for part in other_parts:
        entity = _name(part, True)
        if entity and entity.endswith(issuer_suffix):
            return None
    return {"status": "resolved", "intent": "market", "symbol": symbol, "name": name,
            "symbols": [symbol], "candidates": [{"symbol": symbol, "name": name}]}
