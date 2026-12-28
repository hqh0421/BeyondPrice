"""Shared latest-only overview snapshots, produced by the watch scheduler.

GET is entirely local. A bounded visible scope lease schedules only fixed
indices/current selected daily bars and the existing two-source macro reader.
No disk retention, raw capture, alerts or account/model calls.
"""
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal
from threading import RLock
from time import monotonic, time
import re

from .data.exchange_calendar import coverage
from . import derivatives_cache as derivatives
from .watch_quotes import BTC, CST, PRIMARY, PUBLIC, a_session, enabled, normalize, source_enabled, timestamp

INDICES = {"000001.SH":"XSHG","000300.SH":"XSHG","399006.SZ":"XSHE"}
INDEX_SOURCES = PUBLIC | {PRIMARY}
MACRO = {
    "broad_usd":("index_jan_2006_100","Federal Reserve Board H.10","https://www.federalreserve.gov/releases/h10/current/"),
    "us_real_10y":("percent","U.S. Department of the Treasury","https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_real_yield_curve"),
    "usd_cny":("cny_per_usd","Federal Reserve Board H.10","https://www.federalreserve.gov/releases/h10/current/"),
}
KEYS = ("index","btc","macro",*("daily:"+key for key in INDICES),derivatives.KEY)
LEASE = 75
TTL = {"index":60,"btc":30,"macro":900,**{"daily:"+key:3600 for key in INDICES},derivatives.KEY:derivatives.TTL}
NUM = re.compile(r"-?[0-9]{1,24}(?:\.[0-9]{1,18})?")
def number(x, positive=False, nonnegative=False):
    if not isinstance(x,str) or not NUM.fullmatch(x):
        raise ValueError("bad number")
    v=Decimal(x)
    if positive and v<=0 or nonnegative and v<0:
        raise ValueError("bad number")
    return x

def optional(x, **bounds):
    return None if x is None else number(x, **bounds)

def day(x):
    if not isinstance(x,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",x):
        raise ValueError("bad date")
    return date.fromisoformat(x)

def family(key):
    return "crypto" if key in {"btc",derivatives.KEY} else "macro" if key=="macro" else "stock"

def authorized(key,status):
    if key=="macro":return True # Existing fixed public, no credentials; lease required.
    if key in {"btc",derivatives.KEY}:return bool(status.get("okx_public"))
    return bool(status.get("hithink_market") or status.get("public_ashare_standby"))

def _source(raw, now, status):
    source=raw.get("source")
    if source not in INDEX_SOURCES or not source_enabled(source,status) or raw.get("synthetic") is not False or raw.get("market")!="CN_A_INDEX":
        raise ValueError("index scope")
    receipt=raw.get("received_at");received=timestamp(receipt)
    if not now-7*86400<=received<=now+15:
        raise ValueError("receipt")
    batch=raw.get("provider_batch_at")
    if batch is not None and timestamp(batch)>received+15:
        raise ValueError("batch")
    return {"synthetic":False,"source":source,"market":"CN_A_INDEX","received_at":receipt,"provider_batch_at":batch}

def clean(key, raw, now, status):
    if not isinstance(raw,dict) or raw.get("stale") is True:
        raise ValueError("invalid data")
    if key==derivatives.KEY:return derivatives.clean(raw,now,status)
    if key=="btc":
        q=normalize(BTC,raw,now,status)
        if q is None:raise ValueError("ticker scope")
        values={k:number(raw.get(k),positive=True) for k in ("last_price","open_24h","high_24h","low_24h")}
        if not Decimal(values["low_24h"])<=min(Decimal(values["last_price"]),Decimal(values["open_24h"]))<=max(Decimal(values["last_price"]),Decimal(values["open_24h"]))<=Decimal(values["high_24h"]):
            raise ValueError("ticker bounds")
        return {"synthetic":False,"source":"OKX_PUBLIC","instrument":BTC,"venue":"OKX","product":"SPOT","kind":"ticker","currency":"USDT",
                **values,"volume_24h_btc":optional(raw.get("volume_24h_btc"),nonnegative=True),
                "turnover_24h_usdt":optional(raw.get("turnover_24h_usdt"),nonnegative=True),
                "ticker_generated_at":q["source_at"],"retrieved_at":q["received_at"],"freshness":"fresh"}
    if key=="macro":
        if raw.get("scope")!="local_latest_observations" or not isinstance(raw.get("series"),list) or len(raw["series"])!=3:
            raise ValueError("macro scope")
        received=raw.get("retrieved_at")
        if not now-7*86400<=timestamp(received)<=now+15:raise ValueError("macro receipt")
        today=datetime.fromtimestamp(now,timezone.utc).date()
        rows={}
        for row in raw["series"]:
            if not isinstance(row,dict):raise ValueError('macro row')
            ident=row.get("id")
            if ident not in MACRO or ident in rows or (row.get("unit"),row.get("source"),row.get("source_url"))!=MACRO[ident]:
                raise ValueError("macro identity")
            state=row.get("status")
            if state not in {"available","stale","missing","unavailable"}:raise ValueError("macro state")
            observed,released,value=row.get("observation_date"),row.get("release_date"),row.get("value")
            if state in {"available","stale"}:
                d=day(observed)
                if d>today or (released is not None and not d<=day(released)<=today):
                    raise ValueError("macro date")
                number(value,positive=ident!="us_real_10y")
            elif any(v is not None for v in (observed,released,value)):
                raise ValueError("macro missing")
            rows[ident]={"id":ident,"unit":MACRO[ident][0],"source":MACRO[ident][1],"source_url":MACRO[ident][2],
                         "status":state,"observation_date":observed,"release_date":released,"value":value}
        return {"scope":"local_latest_observations","retrieved_at":received,"series":[rows[i] for i in MACRO]}
    data=_source(raw,now,status)
    items=raw.get("items")
    if not isinstance(items,list):raise ValueError("index items")
    if key=="index":
        if raw.get("kind")!="index_snapshot" or len(items)!=3:raise ValueError("index scope")
        rows={}
        for item in items:
            if not isinstance(item,dict):raise ValueError('index row')
            ident=item.get("thscode")
            if ident not in INDICES or ident in rows or item.get("venue")!=INDICES[ident] or item.get("status") not in {"reported","unavailable"}:
                raise ValueError("index identity")
            row={"thscode":ident,"venue":INDICES[ident],"status":item["status"]}
            if item["status"]=="reported":
                row["last_price"]=number(item.get("last_price"),positive=True)
                for field in ("price_change","price_change_ratio_pct"):
                    row[field]=optional(item.get(field))
                for field in ("volume","turnover"):
                    row[field]=optional(item.get(field),nonnegative=True)
            rows[ident]=row
        return {**data,"kind":"index_snapshot","items":[rows[i] for i in INDICES]}
    symbol=key[6:]
    if raw.get("kind")!="index_daily" or raw.get("thscode")!=symbol or raw.get("venue")!=INDICES[symbol] or raw.get("interval")!="1d" or len(items)>46:
        raise ValueError("daily scope")
    rows=[]
    today=datetime.fromtimestamp(now,CST).date()
    for item in items:
        if not isinstance(item,dict):raise ValueError('daily row')
        d=day(item.get("trading_date"))
        if not today-timedelta(days=45)<=d<today or rows and rows[-1]["trading_date"]>=d.isoformat():raise ValueError("daily date")
        row={"trading_date":d.isoformat(),**{k:number(item.get(k),positive=True) for k in ("open","high","low","close")}}
        if not Decimal(row["low"])<=min(Decimal(row["open"]),Decimal(row["close"]))<=max(Decimal(row["open"]),Decimal(row["close"]))<=Decimal(row["high"]):
            raise ValueError("daily OHLC")
        rows.append(row)
    return {**data,"kind":"index_daily","thscode":symbol,"venue":INDICES[symbol],"interval":"1d",
            "items":rows,"calendar_coverage":coverage(INDICES[symbol],rows)}

class MarketOverview:
    def __init__(self,live,macro,*,disabled=False,clock=monotonic,wall=time):
        self.live,self.macro,self.disabled,self.clock,self.wall=live,macro,disabled,clock,wall
        self.lock=RLock()
        self.interests,self.entries,self.due,self.failures,self.closed_attempts={},{},{},{},{}
        self.obsolete=set()
        self.derivative_leases={};self.derivative_released={}
        self.generation=getattr(live,"_market_revision",live._config_revision)
        self.cursor=0
        self.inflight=None

    def interest(self,body):
        if not isinstance(body,dict):raise ValueError()
        section=body.get("section")
        if section==derivatives.KEY:return self.derivative_interest(body)
        if section=="overview" and set(body)=={"section","index"} and isinstance(body["index"],str) and body["index"] in INDICES:
            keys=("index","btc","daily:"+body["index"])
        elif section=="macro" and set(body)=={"section"}:
            keys=("macro",)
        else:raise ValueError("invalid scope")
        with self.lock:
            until=self.clock()+LEASE
            for key in keys:self.interests[key]=until
        return {"accepted":True,"lease_seconds":LEASE}

    def prune_derivative(self,tick):
        for owners in (self.derivative_leases,self.derivative_released):
            for key,expiry in tuple(owners.items()):
                if tick>=expiry:owners.pop(key,None)
        if self.derivative_leases:self.interests[derivatives.KEY]=max(self.derivative_leases.values())
        else:self.interests.pop(derivatives.KEY,None)

    def derivative_interest(self,body):
        # One fixed public scope, bounded per-tab ownership and cancellation tombstones.
        if (set(body)!={"section","lease_id","active","generation"} or type(body["active"]) is not bool or
                type(body["generation"]) is not int or body["generation"]<0 or
                not isinstance(body["lease_id"],str) or not re.fullmatch(r"[a-f0-9]{32}",body["lease_id"])):
            raise ValueError("invalid derivative interest")
        with self.live._config_lock,self.lock:
            revision=getattr(self.live,"_market_revision",self.live._config_revision)
            self.sync(revision);tick=self.clock();self.prune_derivative(tick);owner=body["lease_id"]
            if body["generation"]!=revision:return {"accepted":False,"lease_seconds":0}
            if not body["active"]:
                if owner in self.derivative_leases or owner in self.derivative_released or len(self.derivative_leases)+len(self.derivative_released)<32:
                    self.derivative_leases.pop(owner,None);self.derivative_released[owner]=tick+LEASE
                self.prune_derivative(tick)
                return {"accepted":True,"lease_seconds":0}
            if (self.disabled or not authorized(derivatives.KEY,self.live.status()) or owner in self.derivative_released or
                    owner not in self.derivative_leases and (len(self.derivative_leases)>=8 or len(self.derivative_leases)+len(self.derivative_released)>=32)):
                return {"accepted":False,"lease_seconds":0}
            self.derivative_leases[owner]=tick+LEASE;self.prune_derivative(tick)
            return {"accepted":True,"lease_seconds":LEASE}

    def sync(self,revision):
        if revision<=self.generation:return
        self.generation=revision
        self.derivative_leases.clear();self.derivative_released.clear();self.interests.pop(derivatives.KEY,None)
        self.entries.pop(derivatives.KEY,None);self.obsolete.discard(derivatives.KEY)
        for key in KEYS:
            if key=="macro":continue
            if key in self.entries:self.obsolete.add(key)
            self.due.pop(key,None);self.failures.pop(key,None);self.closed_attempts.pop(key,None)

    def reserve(self,status,revision,tick,now,watch_btc,group_due):
        """Only called while the shared watch run_lock is held."""
        with self.lock:
            self.sync(revision);self.prune_derivative(tick)
            if revision!=self.generation or self.disabled or self.inflight:return None
            order=[(self.cursor+i)%len(KEYS) for i in range(len(KEYS))]
            for i in order:
                key=KEYS[i]
                if tick>=self.interests.get(key,0) or not authorized(key,status) or (key=="btc" and watch_btc):
                    continue
                if tick<max(self.due.get(key,0),group_due.get(family(key),0)):continue
                prev=self.entries.get(key)
                if prev and key!="macro" and not source_enabled(prev["data"]["source"],status):prev=None
                marker=None
                if key=="index":
                    session,dt=a_session("000001.SH",now)
                    if session=="unknown_calendar":continue
                    if session!="open":
                        data=prev and prev["data"]
                        if session=="after_close" and (not data or key in self.obsolete or datetime.fromtimestamp(timestamp(data["received_at"]),CST)<dt.replace(hour=15,minute=0,second=0,microsecond=0)):
                            marker=(dt.date().isoformat(),"close")
                        elif not data or key in self.obsolete:marker=(dt.date().isoformat(),"cold")
                        else:continue
                        if self.closed_attempts.get(key)==marker:continue
                elif key.startswith("daily:"):
                    session,dt=a_session(key[6:],now)
                    if session=="unknown_calendar":continue
                    if prev and key not in self.obsolete and not self.failures.get(key) and datetime.fromtimestamp(prev["at"],CST).date()==dt.date():
                        # Provider's existing daily contract excludes today;
                        # reread at most once successfully per calendar date.
                        continue
                self.cursor=(i+1)%len(KEYS);self.inflight=key;self.due[key]=tick+TTL[key]
                if marker:self.closed_attempts[key]=marker
                return key
            return None

    def accept(self,key,raw,status,revision,now):
        with self.lock:
            self.sync(revision)
            if revision!=self.generation:return False
            try:data=clean(key,raw,now,status)
            except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,OverflowError):return False
            prev=self.entries.get(key)
            old=prev and prev["data"]
            if key=="btc" and old and timestamp(old["ticker_generated_at"])>timestamp(data["ticker_generated_at"]):return False
            receipt_field="retrieved_at" if key in {"macro","btc",derivatives.KEY} else "received_at"
            if key==derivatives.KEY:
                if not derivatives.usable(data) or old and derivatives.regressed(old,data):return False
                if old and key in self.failures and timestamp(data[receipt_field])<=timestamp(old[receipt_field]):return False
            if old and timestamp(old[receipt_field])>timestamp(data[receipt_field]):return False
            if old and key not in {"macro","btc",derivatives.KEY} and old["source"]==data["source"] and old.get("provider_batch_at") and data.get("provider_batch_at") and timestamp(data["provider_batch_at"])<timestamp(old["provider_batch_at"]):return False
            if key=='index' and not any(r['status']=='reported' for r in data['items']):return False
            if key=='macro' and not any(r['status'] in {'available','stale'} for r in data['series']):return False
            if key=="index" and old and old["source"]==data["source"] and key not in self.obsolete:
                before={r["thscode"]:r for r in old["items"]}
                for i,row in enumerate(data["items"]):
                    previous=before.get(row["thscode"])
                    if row["status"]=="unavailable" and previous and previous["status"]=="reported":
                        data["items"][i]={**previous,"cache_previous":True,"cache_received_at":previous.get("cache_received_at",old["received_at"]),
                                          "cache_batch_at":previous.get("cache_batch_at",old["provider_batch_at"])}
            if key=="macro" and old:
                before={r["id"]:r for r in old["series"]}
                for i,row in enumerate(data["series"]):
                    previous=before.get(row["id"])
                    if previous and previous["status"] in {"available","stale"} and (
                            row["status"] not in {"available","stale"} or day(row["observation_date"])<day(previous["observation_date"]) or (row["observation_date"]==previous["observation_date"] and row["release_date"] and previous["release_date"] and day(row["release_date"])<day(previous["release_date"]))):
                        data["series"][i]={**previous,"status":"stale","cache_previous":True,
                                           "cache_received_at":previous.get("cache_received_at",old["retrieved_at"])}
            if key.startswith("daily:") and old and (not data["items"] or (old["items"] and data["items"][-1]["trading_date"]<old["items"][-1]["trading_date"])):
                return False
            if key=="index" and not any(r["status"]=="reported" for r in data["items"]):return False
            if key=="macro" and not any(r["status"] in {"available","stale"} for r in data["series"]):return False
            if key.startswith("daily:") and not data["items"]:return False
            self.entries[key]={"data":data,"at":timestamp(data[receipt_field])}
            if not old or old.get("source")!=data.get("source") or timestamp(data[receipt_field])>timestamp(old[receipt_field]):
                self.obsolete.discard(key)
            self.failures.pop(key,None)
            return True

    def fail(self,key,limited,tick):
        with self.lock:
            n=min(5,self.failures.get(key,0)+1);self.failures[key]=n
            self.due[key]=tick+max(120 if limited else 0,min(900,30*2**n))

    def refresh(self,key,status,config,revision,stop):
        """Returns whether the logical request hit/rotated on a provider limit."""
        limited=False
        try:
            with self.live._config_lock:
                if self.live._config_revision!=config:return False
            try:
                raw=self.macro.read() if key=="macro" else self.live.query("btc_ticker",None,record_market=False) if key=="btc" else self.live.query("btc_derivatives",None,record_market=False) if key==derivatives.KEY else self.live.index_quotes(None if key=="index" else key[6:])
                limited=(derivatives.limited(raw) if key==derivatives.KEY else isinstance(raw,dict) and "RATE_LIMIT" in str(raw.get("fallback_reason","")))
            except Exception as exc:
                raw=None;limited="LIMIT" in str(getattr(exc,"code",""))
            with self.live._config_lock:
                if stop.is_set() or self.live._config_revision!=config:return limited
                if not self.accept(key,raw,status,revision,self.wall()):
                    self.fail(key,limited,self.clock())
            return limited
        finally:
            with self.lock:self.inflight=None

    def note_watch_btc(self,raw,status,revision,limited=False):
        """Reuse a watched BTC observation, including failure status."""
        if not self.accept("btc",raw,status,revision,self.wall()):
            self.fail("btc",limited,self.clock())
        else:
            with self.lock:self.due["btc"]=self.clock()+TTL["btc"]

    def shared_btc(self,status,revision,now):
        with self.lock:
            self.sync(revision)
            entry=self.entries.get("btc")
            if revision!=self.generation or not entry or "btc" in self.obsolete or "btc" in self.failures or not authorized("btc",status):return None
            data=entry["data"]
            return data if 0<=now-timestamp(data["retrieved_at"])<30 and now-timestamp(data["ticker_generated_at"])<60 else None

    def view(self):
        with self.live._config_lock,self.lock:
            status=self.live.status();self.sync(getattr(self.live,"_market_revision",self.live._config_revision))
            now=self.wall();entries={}
            for key in KEYS:
                entry=self.entries.get(key);data=entry and entry["data"]
                if data and key!="macro" and not source_enabled(data["source"],status):data=None
                if key==derivatives.KEY and data is not None:data=derivatives.view(data,now)
                if not authorized(key,status):state="disabled"
                elif self.disabled:state="paused"
                elif key in self.failures:state="failed"
                elif key=="index" and a_session("000001.SH",now)[0]=="unknown_calendar":state="unknown_calendar"
                elif data is None:state="loading" if key==self.inflight else "waiting"
                elif key in self.obsolete:state="stale"
                elif key=="index" and a_session("000001.SH",now)[0]!="open":state="closed"
                elif key==derivatives.KEY and (now-timestamp(data["retrieved_at"])>=derivatives.STALE or not derivatives.usable(data)):state="stale"
                elif key=="btc" and now-timestamp(data["ticker_generated_at"])>=60:state="stale"
                elif key=="index" and now-timestamp(data["provider_batch_at"] or data["received_at"])>=120:state="stale"
                elif key=="macro" and now-timestamp(data["retrieved_at"])>=1800:state="stale"
                elif key.startswith("daily:") and datetime.fromtimestamp(entry["at"],CST).date()<datetime.fromtimestamp(now,CST).date():state="stale"
                else:state="snapshot"
                entries[key]={"state":state,"data":data}
            return {"version":1,"generation":self.generation,"retention":"session","entries":entries}
