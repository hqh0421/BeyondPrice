"""Strict memory-only projection for the already authorized BTC-USDT-SWAP public view."""
from datetime import datetime, timezone
from decimal import Decimal
import re
from .watch_quotes import timestamp
from .data.okx_derivatives import INSTRUMENT, _view

KEY="btc_derivatives"
TTL=120
STALE=300
NUM=re.compile(r"-?[0-9]{1,24}(?:\.[0-9]{1,30})?")
ERRORS={"LIVE_PROVIDER_LIMITED","LIVE_PROVIDER_INVALID","LIVE_PROVIDER_REJECTED","LIVE_PROVIDER_UNAVAILABLE"}
PARTS=("open_interest","funding")


def number(value,*,signed=False):
    if value is None:return None
    if type(value) is not str or not NUM.fullmatch(value):raise ValueError("invalid derivative number")
    d=Decimal(value)
    if (signed and abs(d)>1) or (not signed and d<0):raise ValueError("invalid derivative number")
    return value


def clean(raw,now,status):
    if (not status.get("okx_public") or not isinstance(raw,dict) or raw.get("synthetic") is not False or
            (raw.get("source"),raw.get("venue"),raw.get("product"),raw.get("instrument"))!=("OKX_PUBLIC","OKX","SWAP",INSTRUMENT)):
        raise ValueError("derivative scope")
    receipt=raw.get("retrieved_at");received=timestamp(receipt)
    if not now-STALE<=received<=now+15:raise ValueError("derivative receipt")
    result={"source":"OKX_PUBLIC","venue":"OKX","product":"SWAP","instrument":INSTRUMENT,"synthetic":False,"retrieved_at":receipt}
    for name in PARTS:
        part=raw.get(name)
        if not isinstance(part,dict):raise ValueError("derivative part")
        state=part.get("status")
        if state=="unavailable":
            error=part.get("error")
            if error not in ERRORS:raise ValueError("derivative error")
            result[name]={"status":"unavailable","error":error};continue
        if state not in {"ok","partial","stale"} or part.get("effective_available_at") is not None:
            raise ValueError("derivative state")
        observed=timestamp(part.get("source_at"));collected=timestamp(part.get("retrieved_at"))
        if not now-7*86400<=observed<=collected+15 or not now-STALE<=collected<=received+15:
            raise ValueError("derivative chronology")
        out={"status":state,"source_at":part["source_at"],"retrieved_at":part["retrieved_at"],"effective_available_at":None}
        if name=="open_interest":
            vals={k:number(part.get(k)) for k in ("contracts","btc","usd")}
            if all(x is None for x in vals.values()):raise ValueError("empty OI")
            if state=="ok" and any(x is None for x in vals.values()):out["status"]="partial"
            out.update(vals)
        else:
            period=timestamp(part.get("settlement_at"))
            nxt=part.get("next_settlement_at")
            if not now-7*86400<=period<=now+7*86400 or (nxt is not None and not period<timestamp(nxt)<=now+7*86400):
                raise ValueError("funding chronology")
            settlement=part.get("settlement_state")
            if settlement not in (None,"processing","settled"):raise ValueError("funding state")
            forecast=number(part.get("forecast_rate"),signed=True)
            settled=number(part.get("last_settled_rate"),signed=True)
            if settled is not None and settlement!="settled":raise ValueError("unsettled rate")
            if forecast is None and settled is None and period>now:raise ValueError("empty funding")
            out.update(forecast_rate=forecast,settlement_at=part["settlement_at"],next_settlement_at=nxt,
                       settlement_state=settlement,last_settled_rate=settled)
            if state=="ok" and (forecast is None or nxt is None):out["status"]="partial"
        result[name]=out
    return view(result,now)


def view(data,now):
    # Existing provider ageing semantics: do not make an expired prediction look
    # like a new settled value; do not mutate persisted receipt/source timestamps.
    return _view(data,datetime.fromtimestamp(now,timezone.utc))


def usable(data):
    return any(data[name]["status"] in {"ok","partial"} for name in PARTS)


def limited(raw):
    return isinstance(raw,dict) and any(isinstance(raw.get(n),dict) and raw[n].get("error")=="LIVE_PROVIDER_LIMITED" for n in PARTS)


def regressed(old,new):
    # A transient loss of a previously usable part retains the prior full observation
    # rather than misleadingly renewing the mixed snapshot's receipt. No cross-scope merge.
    for name in PARTS:
        a,b=old[name],new[name]
        if a["status"] in {"ok","partial"} and b["status"] in {"unavailable","stale"}:return True
        if a.get("source_at") and b.get("source_at") and timestamp(b["source_at"])<timestamp(a["source_at"]):return True
    return False
