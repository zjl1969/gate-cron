#!/usr/bin/env python3
"""VPN Gate SSTP 节�
�检测与优选入口流水线（模板仓�
�）。

流程:
  1. 多源合并抓取 VPN 
Gate 原始节点（官方 API + 活跃 GitHu
b 镜像合并，扩大候选池）
  2. 只�
��留带 TCP 入口的 SSTP 节点（VPN Gate
 的 TCP 端口即 SSTP 端口）
  3. (host,
 port) + (ip, port) 双重去重 → 按 Ping
/Score 预排序 → 按上限截断（保护
 Worker 免费额度）
  4. 并发调用检�
�� Worker（仅对瞬态超时重试，遇 HT
TP 429 自动熔断）
  5. 合并静态多�
�口三网优选域名与优选 API 端点，
并发执行真 Cloudflare 探活（不消耗
 Worker 额度）
  6. 住宅与低延迟出�
��分配多条不同主机的活跃优选入�
��轮换，生成 public/data.json + index.ht
ml + nodes.txt

配置全部来自环境变�
�。模板仓库约定：用户只需在仓�
�里配置 Secret `DOMAIN`，
工作流会拼
出检测地址；本地运行时可以直接
设置 CHECK_WORKER。
"""

from __future__ i
mport annotations

import base64
import csv
i
mport io
import json
import os
import re
impo
rt socket
import ssl
import sys
import thread
ing
import time
from concurrent.futures impor
t ThreadPoolExecutor, as_completed
from datac
lasses import dataclass
from datetime import 
datetime, timezone
from typing import Any, It
erable
from urllib.parse import quote, urlspl
it

import requests
from requests.adapters im
port HTTPAdapter
from urllib3.util.retry impo
rt Retry

for _stream in (sys.stdout, sys.std
err):
    try:
        _stream.reconfigure(en
coding="utf-8", errors="replace")
    except 
Exception:
        pass

# ------------------
---------------------------------------------
------------
# 常量
# ---------------------
---------------------------------------------
---------
REPO_DIR = os.path.dirname(os.path.
abspath(__file__))

SCHEMA_VERSION = 1

# Clo
udflare Workers 免费版每日请求额度�
�仅用于日志占比提示）
CF_FREE_DAILY
_REQUESTS = 100_000

# VPN Gate 没有 HTTPS 
接口，官方 API 只提供 HTTP。
DEFAULT
_VPNGATE_API = "http://www.vpngate.net/api/ip
hone/"
DEFAULT_VPNGATE_MIRROR = (
    "https:
//raw.githubusercontent.com/fdciabdul/Vpngate
-Scraper-API/main/json/data.json"
)
DEFAULT_V
PNGATE_EXTRA_MIRRORS = (
    "https://raw.git
hubusercontent.com/rainsstory/vpngate-mirror/
main/api/iphone/index.html",
    "https://raw
.githubusercontent.com/GeorgeXie2333/vpngate-
list-mirror/main/data/vpngate.csv",
)
DEFAULT
_OPTIMAL_API = ""

# 占位符检测：命中
任意一个就认为用户还没配置
PLACE
HOLDER_MARKERS = ("你的", "YOUR_", "YOUR-",
 "example.com", "yourdomain")

# 20 个三网
优选域名（443）+ 10 个高稳 8443 端�
��变体；运行前由 Runner 直接做真 C
F 探活过滤（零 Worker 额度）
DEFAULT
_EDGE_HOSTS = [
    # 443 优选域名（20 �
��三网优化核心池）
    "mfa.gov.ua:44
3",
    "saas.sin.fan:443",
    "store.ubi.co
m:443",
    "openai.com:443",
    "cf.0sm.com
:443",
    "www.shopify.com:443",
    "cf.877
774.xyz:443",
    "cdns.doon.eu.org:443",
   
 "cdn.664667.xyz:443",
    "www.nexusmods.com
:443",
    "cf.090227.xyz:443",
    "cloudfla
re.182682.xyz:443",
    "cf.licdn.top:443",
 
   "freeyx.cloudflare88.eu.org:443",
    "bes
tcf.onecf.eu.org:443",
    "icook.tw:443",
  
  "www.visa.com.sg:443",
    "www.csgo.com:44
3",
    "ip.sb:443",
    "www.cloudflare-cn.c
om:443",
    # 8443 优选域名（与 443 �
�替分配，降低单端口拥堵与封锁�
�险）
    "saas.sin.fan:8443",
    "cf.0902
27.xyz:8443",
    "cloudflare.182682.xyz:8443
",
    "cf.877774.xyz:8443",
    "cf.0sm.com:
8443",
    "openai.com:8443",
    "www.shopif
y.com:8443",
    "www.visa.com.sg:8443",
    
"icook.tw:8443",
    "ip.sb:8443",
]

NON_TLS
_PORTS = {80, 8080, 8880, 2052, 2082, 2086, 2
095}

# 明确属于永久性失败或限流�
��特征：命中则不再重试，避免白�
�� Cloudflare Worker 额度
NON_RETRYABLE_ERR
OR_MARKERS = (
    "http 400",
    "http 401"
,
    "http 403",
    "http 404",
    "http 4
29",
    "too many requests",
    "quota",
  
  "refused",
    "econnrefused",
    "nxdomai
n",
    "enotfound",
    "no such host",
    
"invalid",
    "unauthorized",
    "auth fail
ed",
)

DATA_CENTER_ORG_KEYWORDS = [
    "GOO
GLE", "AMAZON", "AWS", "MICROSOFT", "OVH", "H
ETZNER", "DIGITALOCEAN",
    "AKAMAI", "CLOUD
FLARE", "FASTLY", "RACKSPACE", "EQUINIX", "LI
NODE", "VULTR",
    "HURRICANE", "TENCENT", "
ALIBABA", "ALIYUN", "LEASEWEB",
]

RESIDENTIA
L_ORG_KEYWORDS = [
    "NTT EAST", "NTT WEST"
, "NTT COMMUNICATIONS", "NTT BROADBAND", "KDD
I", "DOCOMO",
    "SOFTBANK", "AU COMMUNICATI
ONS", "J:COM", "JCOM", "OCN", "BIGLOBE",
    
"IIJ", "SEIKO", "CLEVER-NET", "AT&T", "COMCAS
T", "XFINITY", "VERIZON",
    "TELUS", "ROGER
S", "BELL CANADA", "VODAFONE", "ORANGE", "DEU
TSCHE TELEKOM",
    "BREEZE", "TIM S.P.A", "L
IBERO", "FASTWEB", "FREE FRANCE", "BT OPEN",

]

COUNTRY_ZH = {
    "JP": "日本", "KR": "
韩国", "US": "美国", "CA": "加拿大", "
RU": "俄罗斯",
    "RO": "罗马尼亚", "
TH": "泰国", "VN": "越南", "DE": "德国"
, "FR": "法国",
    "GB": "英国", "UK": "
英国", "SG": "新加坡", "TW": "台湾", "
HK": "香港",
    "CN": "中国", "AU": "澳
大利亚", "NL": "荷兰", "SE": "瑞典", "
CH": "瑞士",
    "IT": "意大利", "ES": "
西班牙", "PL": "波兰", "IN": "印度", "
BR": "巴西",
    "MX": "墨西哥", "ID": "
印度尼西亚", "MY": "马来西亚", "PH":
 "菲律宾",
    "TR": "土耳其", "UA": "�
��克兰", "CZ": "捷克", "GR": "希腊", "P
T": "葡萄牙",
    "FI": "芬兰", "NO": "�
��威", "DK": "丹麦", "IE": "爱尔兰", "B
E": "比利时",
    "AT": "奥地利", "HU":
 "匈牙利", "AR": "阿根廷", "CL": "智�
�", "CO": "哥伦比亚",
    "NZ": "新西�
�", "ZA": "南非", "IL": "以色列", "AE": 
"阿联酋", "SA": "沙特",
    "EG": "埃�
�", "HR": "克罗地亚", "BY": "白俄罗斯
", "GD": "格林纳达",
    "LV": "拉脱维
亚", "EE": "爱沙尼亚", "LT": "立陶宛"
, "SK": "斯洛伐克",
    "SI": "斯洛文�
��亚", "BG": "保加利亚", "RS": "塞尔�
�亚", "GE": "格鲁吉亚",
    "MD": "摩�
�多瓦", "AM": "亚美尼亚", "KZ": "哈萨
克斯坦", "UZ": "乌兹别克斯坦",
    "
MN": "蒙古", "NP": "尼泊尔", "LK": "斯�
��兰卡", "MM": "缅甸",
}

_PROTO_TCP_RE =
 re.compile(r"^proto\s+(tcp|tcp4|tcp6|tcp-cli
ent)\b", re.M)
_REMOTE_RE = re.compile(r"^rem
ote\s+(\S+)\s+(\d+)", re.M)


# -------------
---------------------------------------------
-----------------
# 日志与错误
# -------
---------------------------------------------
-----------------------
_section: str | None 
= None


def log(section: str, msg: str = "")
 -> None:
    global _section
    if section 
!= _section:
        print(f"========== {sect
ion} ==========")
        _section = section

    if msg:
        print(msg, flush=True)



class ConfigError(Exception):
    """配置�
�失或非法；main 会把它转成可读的
失败信息。"""


def die(section: str, ms
g: str, code: int = 2) -> None:
    log(secti
on, f"[失败] {msg}")
    raise SystemExit(c
ode)


# ------------------------------------
---------------------------------------
# 配
置
# ---------------------------------------
------------------------------------
def _env
_int(name: str, default: int, minimum: int = 
0) -> int:
    raw = os.environ.get(name, "")
.strip()
    if not raw:
        return defau
lt
    try:
        value = int(raw)
    exce
pt ValueError:
        raise ConfigError(f"{n
ame} 需要是整数，当前值：{raw!r}") 
from None
    if value < minimum:
        rai
se ConfigError(f"{name} 不能小于 {minimum
}，当前值：{value}")
    return value



def _env_float(name: str, default: float, min
imum: float = 0.0) -> float:
    raw = os.env
iron.get(name, "").strip()
    if not raw:
  
      return default
    try:
        value =
 float(raw)
    except ValueError:
        ra
ise ConfigError(f"{name} 需要是数字，�
�前值：{raw!r}") from None
    if value < 
minimum:
        raise ConfigError(f"{name} �
��能小于 {minimum}，当前值：{value}")

    return value


def _env_bool(name: str, 
default: bool) -> bool:
    raw = os.environ.
get(name, "").strip().lower()
    if not raw:

        return default
    if raw in ("1", "
true", "yes", "on"):
        return True
    
if raw in ("0", "false", "no", "off"):
      
  return False
    return default


def _is_l
oopback_url(url: str) -> bool:
    host = (ur
lsplit(url).hostname or "").lower()
    retur
n host in ("127.0.0.1", "localhost", "::1")



def _is_ip_literal(host: str) -> bool:
    i
f ":" in host:
        return True
    return
 bool(re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}"
, host))


def normalize_worker_base(raw: str
) -> str:
    """把 CHECK_WORKER / DOMAIN �
�一化成以 `sstp=vpn:vpn@` 结尾的检测
地址前缀。

    允许的写法：
     
 - https://abc.workers.dev/check?sstp=vpn:vpn
@
      - abc.workers.dev                （�
��动补 https:// 与 /check?sstp=vpn:vpn@）

      - https://abc.workers.dev/check  （�
�动补查询串）
    """
    value = (raw 
or "").strip()
    if not value:
        rais
e ConfigError(
            "未配置检测 W
orker 地址。请在仓库 Settings → Secr
ets and variables → Actions "
            "
添加 Secret `DOMAIN`（只填 host，例如
 abc.workers.dev），"
            "或本�
�运行时设置环境变量 CHECK_WORKER。"

        )
    lowered = value.lower()
    if
 any(marker.lower() in lowered for marker in 
PLACEHOLDER_MARKERS):
        raise ConfigErr
or(
            "检测地址仍是占位符�
��请在仓库 Settings → Secrets and varia
bles → Actions "
            "添加 Secret
 `DOMAIN`（只填 host，例如 abc.workers.
dev），工作流会自动拼出检测地址
。"
        )
    if not re.match(r"^[A-Za-z
][A-Za-z0-9+.-]*://", value):
        value =
 "https://" + value
    parts = urlsplit(valu
e)
    if not parts.netloc:
        raise Con
figError(f"无法解析检测 Worker 地址�
�{value!r}")

    path = parts.path.rstrip("/
")
    if not path.endswith("/check"):
      
  path = path + "/check"

    query = parts.q
uery
    if "sstp=" not in query:
        que
ry = (query + "&" if query else "") + "sstp=v
pn:vpn@"
    else:
        params = [item for
 item in query.split("&") if item]
        fo
r i, item in enumerate(params):
            i
f item.startswith("sstp="):
                t
arget = item[len("sstp="):]
                i
f "@" not in target:
                    para
ms[i] = "sstp=" + (target or "vpn:vpn") + "@"

        query = "&".join(params)
    return 
f"{parts.scheme}://{parts.netloc}{path}?{quer
y}"


def normalize_endpoint(raw: str) -> str
 | None:
    """把 `IP:端口` / 域名 / IP
v6 归一化成可用的 `host:port` 或 `[v6
]:port`。"""
    text = (raw or "").strip()

    if not text:
        return None
    text
 = text.split("#", 1)[0].strip().split("/", 1
)[0].strip()
    if not text:
        return 
None

    host: str
    port: str
    if text
.startswith("["):
        match = re.fullmatc
h(r"\[([0-9A-Fa-f:.]+)\](?::(\d{1,5}))?", tex
t)
        if not match:
            return N
one
        host = match.group(1)
        por
t = match.group(2) or "443"
    else:
       
 colons = text.count(":")
        if colons =
= 0:
            host, port = text, "443"
   
     elif colons == 1:
            host, port
 = text.rsplit(":", 1)
        else:  # 裸 I
Pv6
            host, port = text, "443"
    
    if colons <= 1 and not re.fullmatch(r"[A-
Za-z0-9.-]+", host):
            return None


    try:
        port_number = int(port)
   
 except ValueError:
        return None
    i
f not 1 <= port_number <= 65535:
        retu
rn None
    if ":" in host:
        return f"
[{host}]:{port_number}"
    return f"{host}:{
port_number}"


def split_host_port(endpoint:
 str, default_port: int = 443) -> tuple[str, 
int]:
    """拆分归一化后的 `host:port
` 或 `[v6]:port`。"""
    text = endpoint.s
trip()
    if text.startswith("["):
        m
atch = re.fullmatch(r"\[([^\]]+)\](?::(\d+))?
", text)
        if match:
            return
 match.group(1), int(match.group(2) or defaul
t_port)
    if ":" in text:
        host, por
t = text.rsplit(":", 1)
        if port.isdig
it():
            return host, int(port)
    
return text, default_port


def parse_edge_ho
sts(raw: str) -> list[str]:
    endpoints: li
st[str] = []
    seen: set[str] = set()
    f
or item in raw.split(","):
        endpoint =
 normalize_endpoint(item)
        if endpoint
 and endpoint not in seen:
            seen.a
dd(endpoint)
            endpoints.append(end
point)
    return endpoints


def derive_node
s_url() -> str:
    """从 GITHUB_REPOSITORY 
推导 nodes.txt 地址；本地运行回退�
��位。"""
    explicit = os.environ.get("NO
DES_URL", "").strip()
    if explicit:
      
  return explicit
    repo = os.environ.get("
GITHUB_REPOSITORY", "").strip()
    if "/" in
 repo:
        owner, name = repo.split("/", 
1)
        if owner and name:
            ret
urn f"https://{owner}.github.io/{name}/nodes.
txt"
    return "https://<owner>.github.io/<r
epo>/nodes.txt"


@dataclass(frozen=True)
cla
ss Config:
    vpngate_api: str
    vpngate_m
irror: str
    worker_base: str
    concurren
cy: int
    check_timeout: float
    deadline
_s: float
    http_timeout: float
    max_che
ck_nodes: int
    public_dir: str
    templat
e_html: str
    edge_hosts: tuple[str, ...]
 
   optimal_api: str
    nodes_url: str
    mi
n_success_ratio: float
    max_residential_pe
r_country: int
    max_datacenter_per_country
: int
    vpngate_extra_mirrors: tuple[str, .
..] = DEFAULT_VPNGATE_EXTRA_MIRRORS
    check
_retries: int = 1
    edge_per_node: int = 3

    fast_latency_ms: int = 1500
    edge_prob
e_timeout: float = 3.5
    probe_edges: bool 
= True
    merge_mirror: bool = True

    @cl
assmethod
    def load(cls) -> "Config":
    
    raw_worker = os.environ.get("CHECK_WORKER
", "").strip()
        if not raw_worker:
   
         domain = os.environ.get("DOMAIN", ""
).strip()
            if domain:
            
    raw_worker = f"https://{domain}/check?sst
p=vpn:vpn@"
        worker_base = normalize_w
orker_base(raw_worker)

        static_raw = 
os.environ.get("HOSTS_ENTRY", "").strip()
   
     if not static_raw:
            static_ra
w = os.environ.get("EDGE_HOSTS", "").strip()

        edge_hosts = parse_edge_hosts(static_
raw) if static_raw else []
        if not edg
e_hosts:
            edge_hosts = [h for h in
 (normalize_endpoint(x) for x in DEFAULT_EDGE
_HOSTS) if h]

        if "VPNGATE_EXTRA_MIRR
ORS" in os.environ:
            extra_mirrors
 = tuple(
                u.strip() for u in 
os.environ["VPNGATE_EXTRA_MIRRORS"].split(","
) if u.strip()
            )
        else:
  
          extra_mirrors = DEFAULT_VPNGATE_EXT
RA_MIRRORS

        return cls(
            v
pngate_api=os.environ.get("VPNGATE_API", DEFA
ULT_VPNGATE_API),
            vpngate_mirror=
os.environ.get("VPNGATE_MIRROR", DEFAULT_VPNG
ATE_MIRROR),
            worker_base=worker_b
ase,
            concurrency=_env_int("CHECK_
CONCURRENCY", 20, minimum=1),
            che
ck_timeout=_env_float("CHECK_TIMEOUT", 25.0, 
minimum=1.0),
            deadline_s=_env_flo
at("CHECK_DEADLINE", 1200.0, minimum=30.0),
 
           http_timeout=_env_float("HTTP_TIME
OUT", 60.0, minimum=5.0),
            max_che
ck_nodes=_env_int("MAX_CHECK_NODES", 150),
  
          public_dir=os.environ.get("PUBLIC_D
IR", os.path.join(REPO_DIR, "public")),
     
       template_html=os.path.join(REPO_DIR, "
web", "index.html"),
            edge_hosts=t
uple(edge_hosts),
            optimal_api=os.
environ.get("OPTIMAL_API", DEFAULT_OPTIMAL_AP
I),
            nodes_url=derive_nodes_url(),

            min_success_ratio=_env_float("MI
N_SUCCESS_RATIO", 0.0, minimum=0.0),
        
    max_residential_per_country=_env_int("MAX
_RESIDENTIAL_PER_COUNTRY", 50),
            m
ax_datacenter_per_country=_env_int("MAX_DATAC
ENTER_PER_COUNTRY", 30),
            vpngate_
extra_mirrors=extra_mirrors,
            chec
k_retries=_env_int("CHECK_RETRIES", 1, minimu
m=0),
            edge_per_node=_env_int("EDG
E_PER_NODE", 3, minimum=1),
            fast_
latency_ms=_env_int("FAST_LATENCY_MS", 1500, 
minimum=0),
            edge_probe_timeout=_e
nv_float("EDGE_PROBE_TIMEOUT", 3.5, minimum=0
.5),
            probe_edges=_env_bool("PROBE
_EDGES", True),
            merge_mirror=_env
_bool("MERGE_MIRROR", True),
        )


# --
---------------------------------------------
----------------------------
# HTTP
# -------
---------------------------------------------
-----------------------
def make_session(pool
_size: int = 32, retries: int = 2) -> request
s.Session:
    session = requests.Session()
 
   if retries > 0:
        retry: Retry | int
 = Retry(
            total=retries,
        
    connect=retries,
            read=retries
,
            backoff_factor=0.5,
           
 status_forcelist=(429, 500, 502, 503, 504),

            allowed_methods=frozenset({"GET"}
),
            raise_on_status=False,
       
 )
    else:
        retry = 0
    adapter = 
HTTPAdapter(
        pool_connections=pool_si
ze,
        pool_maxsize=pool_size,
        m
ax_retries=retry,
    )
    session.mount("ht
tps://", adapter)
    session.mount("http://"
, adapter)
    session.headers.update({"User-
Agent": "Mozilla/5.0 (compatible; gate-checke
r)"})
    return session


# ----------------
---------------------------------------------
--------------
# 数据抓取与解析（支�
��多源合并扩大候选池）
# ----------
---------------------------------------------
--------------------
def _parse_mirror_respon
se(resp: requests.Response) -> list[dict[str,
 Any]]:
    text = resp.text or ""
    head =
 "\n".join(text.splitlines()[:10])
    if "Ho
stName" in head:
        return parse_csv(tex
t)
    return parse_mirror_json(resp.json())



def fetch_vpngate(cfg: Config, session: req
uests.Session) -> tuple[list[dict[str, Any]],
 str]:
    combined: list[dict[str, Any]] = [
]
    has_primary = False
    mirror_hits = 0


    try:
        log("VPN GATE", f"获取�
�方 API: {cfg.vpngate_api}")
        resp = 
session.get(cfg.vpngate_api, timeout=cfg.http
_timeout)
        resp.raise_for_status()
   
     rows = parse_csv(resp.text)
        if r
ows:
            log("VPN GATE", f"主源(官
方 API) 获取到 {len(rows)} 个原始节�
�")
            combined.extend(rows)
       
     has_primary = True
        else:
       
     log("VPN GATE", "主源(官方 API) 返�
�� 0 行数据")
    except Exception as exc:
  # noqa: BLE001 - 需要降级/合并镜像

        log("VPN GATE", f"官方 API 获取�
�败: {exc}")

    raw_mirrors: list[str] = [
]
    for url in (*cfg.vpngate_extra_mirrors,
 cfg.vpngate_mirror):
        cleaned = (url 
or "").strip()
        if cleaned and cleaned
 not in raw_mirrors:
            raw_mirrors.
append(cleaned)

    # 本地集成测试仅 
mock 主源时不意外访问外网默认镜�
��；若显式提供本地镜像桩则正常�
��行
    if _is_loopback_url(cfg.vpngate_api
):
        raw_mirrors = [u for u in raw_mirr
ors if _is_loopback_url(u)]

    if cfg.merge
_mirror or not combined:
        mirror_timeo
ut = min(cfg.http_timeout, 25.0)
        for 
url in raw_mirrors:
            try:
        
        label = "补充镜像" if combined el
se "回退镜像"
                log("VPN GA
TE", f"获取{label}: {url}")
               
 resp = session.get(url, timeout=mirror_timeo
ut)
                resp.raise_for_status()
 
               rows = _parse_mirror_response(
resp)
                if rows:
              
      log("VPN GATE", f"{label}获取到 {len
(rows)} 个原始节点")
                   
 combined.extend(rows)
                    mi
rror_hits += 1
                    if not cfg
.merge_mirror:
                        break

            except Exception as exc:  # noqa:
 BLE001
                log("VPN GATE", f"镜
像获取失败(忽略继续): {exc}")

    i
f not combined:
        die("VPN GATE", "官�
�� API 与回退镜像均不可用，数据�
�完全失败")

    if has_primary and mirro
r_hits:
        source = (
            f"vpng
ate.net/api/iphone + {mirror_hits} mirrors"
 
           if mirror_hits > 1
            els
e "vpngate.net/api/iphone + github-mirror"
  
      )
    elif has_primary:
        source 
= "vpngate.net/api/iphone"
    elif mirror_hi
ts == 1:
        source = "github-mirror"
   
 else:
        source = f"{mirror_hits} mirro
rs"
    return combined, source


def parse_c
sv(text: str) -> list[dict[str, Any]]:
    li
nes = [ln for ln in text.splitlines() if ln.s
trip()]
    header_idx = None
    for i, line
 in enumerate(lines):
        if line.lstrip(
"#").startswith("HostName"):
            head
er_idx = i
            break
    if header_id
x is None:
        raise RuntimeError("找不
到 CSV 表头行 (HostName)")

    header = 
[h.strip().lstrip("*").lower() for h in lines
[header_idx].lstrip("#").split(",")]
    colu
mn = {name: idx for idx, name in enumerate(he
ader) if name}

    def pick(*names: str, def
ault: int | None = None) -> int | None:
     
   for name in names:
            if name in 
column:
                return column[name]
 
       return default

    idx_host = pick("h
ostname", default=0)
    idx_ip = pick("ip", 
default=1)
    idx_long = pick("countrylong",
 default=5)
    idx_short = pick("countryshor
t", default=6)
    idx_ping = pick("ping")
  
  idx_score = pick("score")
    idx_config = 
pick("openvpn_configdata_base64")
    if idx_
config is None:
        idx_config = next(
  
          (i for i, name in enumerate(header)
 if "base64" in name),
            len(header
) - 1,
        )

    rows: list[dict[str, An
y]] = []
    for line in lines[header_idx + 1
:]:
        if line.startswith(("*", "#")):
 
           continue
        try:
            
fields = next(csv.reader(io.StringIO(line)))

        except Exception:  # noqa: BLE001 - �
��行直接跳过
            continue
      
  if len(fields) <= max(idx_host or 0, idx_ip
 or 0):
            continue

        def cel
l(index: int | None) -> str:
            if i
ndex is None or index >= len(fields):
       
         return ""
            return fields[
index].strip()

        host = cell(idx_host)

        ip = cell(idx_ip)
        if not hos
t or not ip:
            continue

        de
f to_int(index: int | None) -> int | None:
  
          raw = cell(index)
            retur
n int(raw) if raw.isdigit() else None

      
  rows.append(
            {
                
"host": host,
                "ip": ip,
     
           "country_long": cell(idx_long),
  
              "country_short": cell(idx_short
),
                "config_b64": cell(idx_con
fig),
                "ping": to_int(idx_ping
),
                "score": to_int(idx_score)
,
            }
        )
    return rows


d
ef parse_mirror_json(data: Any) -> list[dict[
str, Any]]:
    servers: list[dict[str, Any]]
 = []
    items = data if isinstance(data, li
st) else [data]
    for item in items:
      
  if isinstance(item, dict) and isinstance(it
em.get("servers"), list):
            servers
.extend(item["servers"])
        elif isinsta
nce(item, dict) and item.get("hostname"):
   
         servers.append(item)

    rows: list
[dict[str, Any]] = []
    for server in serve
rs:
        if not isinstance(server, dict):

            continue
        host = str(serve
r.get("hostname") or server.get("host") or ""
).strip()
        ip = str(server.get("ip") o
r "").strip()
        if not host or not ip:

            continue

        def as_int(key:
 str) -> int | None:
            try:
       
         return int(str(server.get(key) or ""
).strip())
            except (TypeError, Val
ueError):
                return None

      
  rows.append(
            {
                
"host": host,
                "ip": ip,
     
           "country_long": str(
             
       server.get("countrylong") or server.ge
t("country_long") or server.get("country") or
 ""
                ).strip(),
              
  "country_short": str(
                    s
erver.get("countryshort") or server.get("coun
try_short") or ""
                ).strip(),

                "config_b64": str(
          
          server.get("openvpn_configdata_base
64") or server.get("config_b64") or ""
      
          ).strip(),
                "ping": 
as_int("ping"),
                "score": as_i
nt("score"),
            }
        )
    retu
rn rows


# ---------------------------------
------------------------------------------
# 
筛选 SSTP 节点
# ------------------------
---------------------------------------------
------
@dataclass
class Node:
    host: str
 
   port: int
    ip: str
    country: str
   
 country_code: str
    ping: int | None = Non
e
    score: int | None = None

    def to_di
ct(self) -> dict[str, Any]:
        return {

            "host": self.host,
            "p
ort": self.port,
            "ip": self.ip,
 
           "country": self.country,
         
   "country_code": self.country_code,
       
     "ping": self.ping,
            "score": 
self.score,
        }


def to_sstp_nodes(row
s: Iterable[dict[str, Any]]) -> list[Node]:
 
   nodes: list[Node] = []
    for row in rows
:
        config_b64 = row.get("config_b64") 
or ""
        if not config_b64:
            
continue
        try:
            config = ba
se64.b64decode(config_b64, validate=False).de
code("utf-8", "replace")
        except Excep
tion:  # noqa: BLE001
            continue
  
      if not _PROTO_TCP_RE.search(config):
  
          continue
        match = _REMOTE_RE
.search(config)
        if not match:
       
     continue
        port = int(match.group(
2))
        if not 1 <= port <= 65535:
      
      continue

        host = (row.get("host
") or "").strip().lower()
        if not host
:
            continue
        # VPN Gate 主
机名有时是 public-vpn-153，有时已是
完整域名
        if "." not in host:
    
        host = f"{host}.opengw.net"

        
nodes.append(
            Node(
             
   host=host,
                port=port,
    
            ip=(row.get("ip") or "").strip(),

                country=(row.get("country_lo
ng") or "").strip(),
                country_
code=(row.get("country_short") or "").strip()
.upper(),
                ping=row.get("ping"
),
                score=row.get("score"),
  
          )
        )
    return nodes


def 
dedupe_nodes(nodes: Iterable[Node]) -> list[N
ode]:
    """按 (host, port) 与 (ip, port) 
双重去重，避免多源合并后重复检
测同一台机器。"""
    seen_host: set[t
uple[str, int]] = set()
    seen_ip: set[tupl
e[str, int]] = set()
    unique: list[Node] =
 []
    for node in nodes:
        host_key =
 (node.host, node.port)
        ip_key = (nod
e.ip, node.port)
        if host_key in seen_
host or (node.ip and ip_key in seen_ip):
    
        continue
        seen_host.add(host_k
ey)
        if node.ip:
            seen_ip.a
dd(ip_key)
        unique.append(node)
    re
turn unique


def prioritize(nodes: list[Node
]) -> list[Node]:
    """按 Ping 升序、Sc
ore 降序预排序，让抽样先测质量�
�好的节点。"""
    return sorted(
      
  nodes,
        key=lambda n: (n.ping is Non
e, n.ping or 0, -(n.score or 0), n.host),
   
 )


# --------------------------------------
-------------------------------------
# 分�
�（以 Worker 的出口信息为准，缺失
时才看 Operator 关键字）
# -----------
---------------------------------------------
-------------------
def classify_network(org:
 str | None, is_datacenter: bool | None) -> s
tr:
    if is_datacenter is True:
        ret
urn "datacenter"
    if is_datacenter is Fals
e:
        return "residential"
    upper = (
org or "").upper()
    if upper:
        if a
ny(keyword in upper for keyword in DATA_CENTE
R_ORG_KEYWORDS):
            return "datacent
er"
        if any(keyword in upper for keywo
rd in RESIDENTIAL_ORG_KEYWORDS):
            
return "residential"
    return "unknown"


#
 --------------------------------------------
-------------------------------
# 检测（�
�能重试 + HTTP 429 熔断，保护 Cloudfl
are Worker 免费额度）
# ----------------
---------------------------------------------
--------------
def _is_retryable_failure(resu
lt: dict[str, Any]) -> bool:
    if result.ge
t("success") or result.get("rate_limited"):
 
       return False
    err = str(result.get(
"error") or "").lower()
    if not err:
     
   return True
    return not any(marker in e
rr for marker in NON_RETRYABLE_ERROR_MARKERS)



def _check_once(
    node: Node,
    sessi
on: requests.Session,
    worker_base: str,
 
   timeout: float,
) -> dict[str, Any]:
    r
esult: dict[str, Any] = node.to_dict()
    re
sult.update(
        {
            "protocol"
: "sstp",
            "link": f"sstp://vpn:vp
n@{node.host}:{node.port}",
            "stat
us": "failed",
            "success": False,

            "checked_at": datetime.now(timezo
ne.utc).strftime("%Y-%m-%d %H:%M UTC"),
     
       "exit": None,
            "latency_ms"
: None,
            "colo": None,
           
 "error": None,
            "worker_error": F
alse,
            "rate_limited": False,
    
        "residential": "unknown",
        }
 
   )
    url = worker_base + quote(f"{node.ho
st}:{node.port}", safe="")
    try:
        r
esponse = session.get(url, timeout=timeout)
 
       if response.status_code != 200:
      
      result["error"] = f"HTTP {response.stat
us_code}"
            result["worker_error"] 
= True
            if response.status_code ==
 429:
                result["rate_limited"] 
= True
            return result

        pay
load = response.json()
        success = bool
(payload.get("success"))
        result["succ
ess"] = success
        result["status"] = "s
uccess" if success else "failed"
        resu
lt["latency_ms"] = payload.get("responseTime"
)
        result["colo"] = payload.get("colo"
)
        result["error"] = None if success e
lse (
            payload.get("error") or pay
load.get("message") or "check failed"
       
 )

        exit_info = payload.get("exit") o
r {}
        if success and exit_info:
      
      asn = exit_info.get("asn") or {}
      
      org = str(asn.get("org") or asn.get("na
me") or "")
            result["exit"] = {
  
              "ip": exit_info.get("ip"),
    
            "country": exit_info.get("country
"),
                "country_code": exit_info
.get("country_code"),
                "city":
 exit_info.get("city"),
                "cont
inent": exit_info.get("continent"),
         
       "asn": asn.get("asn"),
               
 "org": org,
                "is_datacenter":
 exit_info.get("is_datacenter"),
            
}
            result["residential"] = classif
y_network(org, exit_info.get("is_datacenter")
)
        elif success:
            result["r
esidential"] = "unknown"
        return resul
t
    except Exception as exc:  # noqa: BLE00
1 - 单节点失败不影响整体
        re
sult["error"] = f"{type(exc).__name__}: {exc}
"
        result["worker_error"] = True
     
   return result


def check_one(
    node: N
ode,
    session: requests.Session,
    worke
r_base: str,
    timeout: float,
    retries:
 int = 0,
    retry_delay: float = 1.5,
    s
top_event: threading.Event | None = None,
) -
> dict[str, Any]:
    if stop_event is not No
ne and stop_event.is_set():
        stub = no
de.to_dict()
        stub.update(
           
 {
                "protocol": "sstp",
      
          "link": f"sstp://vpn:vpn@{node.host
}:{node.port}",
                "status": "fa
iled",
                "success": False,
    
            "checked_at": datetime.now(timezo
ne.utc).strftime("%Y-%m-%d %H:%M UTC"),
     
           "exit": None,
                "lat
ency_ms": None,
                "colo": None,

                "error": "Worker 限流保�
�，已跳过剩余检测",
                "
worker_error": True,
                "rate_li
mited": True,
                "residential": 
"unknown",
                "attempts": 0,
   
         }
        )
        return stub

   
 attempts = 1
    result = _check_once(node, 
session, worker_base, timeout)
    if result.
get("rate_limited") and stop_event is not Non
e:
        stop_event.set()
        result["a
ttempts"] = attempts
        return result

 
   for _ in range(max(0, retries)):
        i
f result.get("success") or not _is_retryable_
failure(result):
            break
        if
 stop_event is not None and stop_event.is_set
():
            break
        if retry_delay 
> 0:
            time.sleep(retry_delay)
    
    attempts += 1
        result = _check_onc
e(node, session, worker_base, timeout)
      
  if result.get("rate_limited") and stop_even
t is not None:
            stop_event.set()
 
           break

    result["attempts"] = at
tempts
    return result


def check_all(
   
 nodes: list[Node],
    session: requests.Ses
sion,
    cfg: Config,
) -> tuple[list[dict[s
tr, Any]], int]:
    """并发检测；返回
 (结果列表, 因整体超时未完成的�
�量)。"""
    results: list[dict[str, Any]]
 = []
    deadline = time.monotonic() + cfg.d
eadline_s
    retries = 0 if _is_loopback_url
(cfg.worker_base) else cfg.check_retries
    
stop_event = threading.Event()
    with Threa
dPoolExecutor(max_workers=cfg.concurrency) as
 pool:
        futures = {
            pool.s
ubmit(
                check_one, node, sessi
on, cfg.worker_base, cfg.check_timeout, retri
es, 1.5, stop_event
            ): node
     
       for node in nodes
        }
        pe
nding = set(futures)
        try:
           
 for future in as_completed(pending, timeout=
max(0.1, deadline - time.monotonic())):
     
           pending.discard(future)
          
      results.append(future.result())
       
 except TimeoutError:
            log("CLOUDF
LARE WORKER", f"整体检测超时（{cfg.dea
dline_s:.0f}s），未完成的节点按失�
�处理")

    timed_out = 0
    for future i
n pending:
        node = futures[future]
   
     if future.done() and not future.cancelle
d():
            # 截止瞬间刚好完成�
�请求，结果依然有效，不要丢掉
 
           try:
                results.appen
d(future.result())
                continue
 
           except Exception:  # noqa: BLE001

                pass
        future.cancel()

        stub = node.to_dict()
        stub.up
date(
            {
                "protocol
": "sstp",
                "link": f"sstp://v
pn:vpn@{node.host}:{node.port}",
            
    "status": "failed",
                "succ
ess": False,
                "checked_at": da
tetime.now(timezone.utc).strftime("%Y-%m-%d %
H:%M UTC"),
                "exit": None,
   
             "latency_ms": None,
            
    "colo": None,
                "error": "�
��体检测超时，未完成",
             
   "worker_error": False,
                "re
sidential": "unknown",
                "attem
pts": 0,
            }
        )
        resu
lts.append(stub)
        timed_out += 1

    
if stop_event.is_set():
        log("CLOUDFLA
RE WORKER", "检测到 HTTP 429 限流，已�
��动熔断剩余检测以保护免费额度"
)
    return results, timed_out


# ---------
---------------------------------------------
---------------------
# 优选入口（API �
�并 + Cloudflare 探活 + 443/非 443 交替
排序；零 Worker 额度消耗）
# -------
---------------------------------------------
-----------------------
def fetch_optimal_end
points(cfg: Config, session: requests.Session
) -> list[str]:
    raw = (cfg.optimal_api or
 "").strip()
    if not raw:
        return [
]
    endpoints: list[str] = []
    seen: set
[str] = set()
    for url in (u.strip() for u
 in raw.split(",") if u.strip()):
        try
:
            log("OPTIMAL API", f"请求优�
�� API: {url}")
            response = sessio
n.get(url, timeout=min(cfg.http_timeout, 15))

            if response.status_code != 200:

                log("OPTIMAL API", f"API 返�
��状态码异常: {response.status_code}")
 
               continue
            count = 0

            for line in response.text.splitl
ines():
                endpoint = normalize_
endpoint(line)
                if endpoint an
d endpoint not in seen:
                    s
een.add(endpoint)
                    endpoin
ts.append(endpoint)
                    count
 += 1
            log("OPTIMAL API", f"成功
从 API 获取到 {count} 个优选端点")
 
       except Exception as exc:  # noqa: BLE0
01
            log("OPTIMAL API", f"拉取优
选 API 失败 ({url}): {exc}")
    return en
dpoints


def probe_one_edge(endpoint: str, t
imeout: float) -> tuple[str, int, bool, int |
 None]:
    """执行 TCP/TLS + /cdn-cgi/trac
e 校验，剔除失联或已脱离 Cloudflar
e 的优选入口。"""
    host, port = spli
t_host_port(endpoint, 443)
    is_ip = _is_ip
_literal(host)
    # 使用入口自身域名
做 SNI/Host 校验（不能使用 workers.de
v，否则第三方 CF 域会拒绝 SNI）
  
  sni = None if is_ip else host
    req_host 
= "cloudflare.com" if is_ip else host
    req
 = (
        f"GET /cdn-cgi/trace HTTP/1.1\r\
n"
        f"Host: {req_host}\r\n"
        f"
User-Agent: Mozilla/5.0\r\n"
        f"Connec
tion: close\r\n\r\n"
    ).encode("ascii", er
rors="ignore")

    t0 = time.monotonic()
   
 try:
        with socket.create_connection((
host, port), timeout=timeout) as sock:
      
      sock.settimeout(timeout)
            if
 port not in NON_TLS_PORTS:
                c
tx = ssl.create_default_context()
           
     ctx.check_hostname = False
             
   ctx.verify_mode = ssl.CERT_NONE
          
      with ctx.wrap_socket(sock, server_hostn
ame=sni) as tls_sock:
                    tls
_sock.sendall(req)
                    raw = 
_recv_http_sample(tls_sock)
            else:

                sock.sendall(req)
          
      raw = _recv_http_sample(sock)

        
first_line = raw.splitlines()[0].lower() if r
aw else ""
        lower = raw.lower()
      
  is_cf = ("colo=" in lower) or (
           
 "200 ok" in first_line and ("cf-ray:" in low
er or "server: cloudflare" in lower)
        
)
        if not is_cf:
            return en
dpoint, port, False, None
        ms = int((t
ime.monotonic() - t0) * 1000)
        return 
endpoint, port, True, ms
    except Exception
:  # noqa: BLE001
        return endpoint, po
rt, False, None


def _recv_http_sample(sock:
 socket.socket, limit: int = 4096) -> str:
  
  chunks: list[bytes] = []
    received = 0
 
   while received < limit:
        try:
     
       data = sock.recv(min(2048, limit - rec
eived))
        except socket.timeout:
      
      break
        if not data:
            
break
        chunks.append(data)
        rec
eived += len(data)
        if b"colo=" in dat
a.lower():
            break
    return b"".j
oin(chunks).decode("utf-8", errors="ignore")



def probe_edge_hosts(endpoints: list[str], 
timeout: float) -> list[str]:
    """并发�
�活优选入口，按延迟排序并交替�
�列 443 与非 443 端口，同时输出失�
��名单。"""
    if not endpoints:
        
return []
    alive_443: list[tuple[int, str]
] = []
    alive_other: list[tuple[int, str]]
 = []
    failed: list[str] = []
    workers 
= min(16, max(1, len(endpoints)))
    with Th
readPoolExecutor(max_workers=workers) as pool
:
        futures = [pool.submit(probe_one_ed
ge, ep, timeout) for ep in endpoints]
       
 for fut in as_completed(futures):
          
  ep, port, ok, ms = fut.result()
           
 if ok and ms is not None:
                if
 port == 443:
                    alive_443.a
ppend((ms, ep))
                else:
       
             alive_other.append((ms, ep))
   
         else:
                failed.append(
ep)

    alive_443.sort(key=lambda x: x[0])
 
   alive_other.sort(key=lambda x: x[0])

    
interleaved: list[str] = []
    i = j = 0
   
 while i < len(alive_443) or j < len(alive_ot
her):
        if i < len(alive_443):
        
    interleaved.append(alive_443[i][1])
     
       i += 1
        if j < len(alive_other)
:
            interleaved.append(alive_other[
j][1])
            j += 1

    log(
        "
EDGE POOL",
        f"真 CF 优选探活: �
�选 {len(endpoints)} -> 可用 {len(interlea
ved)} "
        f"(443端口 {len(alive_443)}
 / 其他端口 {len(alive_other)})",
    )
 
   if failed:
        log("EDGE POOL", f"失�
��/非CF优选入口 ({len(failed)}): {', '.j
oin(sorted(failed))}")
    return interleaved



def resolve_edge_hosts(cfg: Config, sessio
n: requests.Session) -> tuple[list[str], int]
:
    """返回 (可用优选入口列表, �
�并去重后的总候选入口数)。"""
   
 api_endpoints = fetch_optimal_endpoints(cfg,
 session)
    combined: list[str] = []
    se
en: set[str] = set()
    for endpoint in api_
endpoints + list(cfg.edge_hosts):
        if 
endpoint and endpoint not in seen:
          
  seen.add(endpoint)
            combined.app
end(endpoint)
    if not combined:  # 双保�
��：静态池在 Config 里已兜底，这�
�再兜一次
        combined = [h for h in 
(normalize_endpoint(x) for x in DEFAULT_EDGE_
HOSTS) if h]
    total_candidates = len(combi
ned)
    log(
        "EDGE POOL",
        f"
入口地址池: 静态/配置 {len(cfg.edge_
hosts)} 个, API {len(api_endpoints)} 个, �
�并 {total_candidates} 个",
    )
    if cf
g.probe_edges and not _is_loopback_url(cfg.wo
rker_base):
        probed = probe_edge_hosts
(combined, cfg.edge_probe_timeout)
        if
 probed:
            return probed, total_can
didates
        log("EDGE POOL", "探活全�
�失败，回退使用原始合并列表")
  
  return combined, total_candidates


def get
_combined_edge_hosts(cfg: Config, session: re
quests.Session) -> list[str]:
    active, _ =
 resolve_edge_hosts(cfg, session)
    return 
active


# ----------------------------------
-----------------------------------------
# �
��物
# -------------------------------------
--------------------------------------
def sa
nitize_remark(text: str) -> str:
    """备�
�会出现在 nodes.txt 的 `入口#备注$�
�接` 里，去掉分隔符与换行。"""
  
  return re.sub(r"[#$\r\n]", "", text).strip(
) or "节点"


def build_outputs(
    result
s: list[dict[str, Any]],
    raw_count: int,

    sstp_count: int,
    source: str,
    wor
ker_host: str,
    duration_s: float,
    tim
ed_out: int,
    edge_total: int = 0,
    edg
e_alive: int = 0,
    worker_requests: int = 
0,
) -> dict[str, Any]:
    available = [r fo
r r in results if r.get("success")]
    count
ries: dict[str, dict[str, Any]] = {}
    for 
node in available:
        code = (node.get("
country_code") or "").upper() or "??"
       
 name = node.get("country") or COUNTRY_ZH.get
(code) or code
        group = countries.setd
efault(
            code, {"code": code, "nam
e": name, "count": 0, "residential": 0, "data
center": 0, "unknown": 0, "nodes": []}
      
  )
        if group["name"] == code and name
:
            group["name"] = name
        gr
oup["nodes"].append(node)

    for group in c
ountries.values():
        group["count"] = l
en(group["nodes"])
        group["residential
"] = sum(1 for n in group["nodes"] if n.get("
residential") == "residential")
        group
["datacenter"] = sum(1 for n in group["nodes"
] if n.get("residential") == "datacenter")
  
      group["unknown"] = group["count"] - gro
up["residential"] - group["datacenter"]
     
   group["nodes"].sort(
            key=lambd
a n: (n.get("residential") != "residential", 
n.get("latency_ms") is None, n.get("latency_m
s") or 0)
        )

    stats = {
        "r
aw_nodes": raw_count,
        "sstp_nodes": s
stp_count,
        "checked": len(results),
 
       "success": len(available),
        "fa
iled": len(results) - len(available),
       
 "worker_errors": sum(1 for r in results if r
.get("worker_error")),
        "worker_reques
ts": worker_requests,
        "timed_out": ti
med_out,
        "countries": len(countries),

        "residential_est": sum(1 for n in av
ailable if n.get("residential") == "residenti
al"),
        "datacenter_est": sum(1 for n i
n available if n.get("residential") == "datac
enter"),
        "unknown_est": sum(1 for n i
n available if n.get("residential") == "unkno
wn"),
        "edge_total": edge_total,
     
   "edge_alive": edge_alive,
    }
    return
 {
        "schema_version": SCHEMA_VERSION,

        "generated_at": datetime.now(timezone
.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
    
    "source": source,
        "worker_host": 
worker_host,
        "duration_s": round(dura
tion_s, 1),
        "stats": stats,
        "
countries": countries,
    }


def build_node
s_text(data: dict[str, Any], edge_hosts: list
[str], cfg: Config) -> str:
    """生成订�
��清单；住宅与低延迟出口分配多�
��不同主机的活跃优选入口互为备�
��。"""
    if not edge_hosts:
        raise
 ConfigError("优选入口池为空，无法�
��成 nodes.txt")
    lines: list[str] = []
 
   seen_links: set[str] = set()
    index = 0

    ordered = sorted(
        data["countrie
s"].items(),
        key=lambda kv: (-int(kv[
1].get("count") or 0), str(kv[1].get("code") 
or kv[0])),
    )
    for code, group in orde
red:
        name = COUNTRY_ZH.get(code) or g
roup.get("name") or code
        nodes = sort
ed(
            group["nodes"],
            k
ey=lambda n: (n.get("residential") != "reside
ntial", n.get("latency_ms") is None, n.get("l
atency_ms") or 0),
        )
        resident
ial = [n for n in nodes if n.get("residential
") == "residential"]
        others = [n for 
n in nodes if n.get("residential") != "reside
ntial"]
        res_picked = (
            re
sidential
            if cfg.max_residential_
per_country == 0
            else residential
[: cfg.max_residential_per_country]
        )

        other_picked = (
            others

            if cfg.max_datacenter_per_country
 == 0
            else others[: cfg.max_datac
enter_per_country]
        )
        chosen =
 res_picked + other_picked
        counters =
 {"residential": 0, "datacenter": 0, "unknown
": 0}
        for node in chosen:
           
 link = f"sstp://vpn:vpn@{node['host']}:{node
['port']}"
            if link in seen_links:

                continue
            seen_li
nks.add(link)
            kind_key = node.get
("residential") if node.get("residential") in
 counters else "unknown"
            counters
[kind_key] += 1
            kind = {"resident
ial": "住宅", "datacenter": "机房", "unkn
own": "未知"}[kind_key]

            latenc
y = node.get("latency_ms")
            is_fas
t = latency is not None and latency <= cfg.fa
st_latency_ms
            copies = cfg.edge_p
er_node if (kind_key == "residential" or is_f
ast) else 1
            copies = max(1, min(c
opies, len(edge_hosts)))

            # 优�
�为同一节点挑选不同优选域名，�
�免 443/8443 重复绑定到同一个域名�
��
            used_hosts: set[str] = set()
 
           picked_entries: list[str] = []
   
         scanned = 0
            while len(pi
cked_entries) < copies and scanned < len(edge
_hosts):
                candidate = edge_hos
ts[index % len(edge_hosts)]
                i
ndex += 1
                scanned += 1
      
          cand_host, _ = split_host_port(cand
idate, 443)
                if cand_host not 
in used_hosts:
                    used_hosts
.add(cand_host)
                    picked_en
tries.append(candidate)

            fallback
_scanned = 0
            while len(picked_ent
ries) < copies and fallback_scanned < len(edg
e_hosts):
                candidate = edge_ho
sts[index % len(edge_hosts)]
                
index += 1
                fallback_scanned +
= 1
                if candidate not in picke
d_entries:
                    picked_entries
.append(candidate)

            for line_idx,
 entry in enumerate(picked_entries, start=1):

                suffix = f"-线{line_idx}" i
f len(picked_entries) > 1 else ""
           
     remark = sanitize_remark(f"{name}-{kind}
-{counters[kind_key]:02d}{suffix}")
         
       lines.append(f"{entry}#{remark}${link}
")
    return "\n".join(lines) + ("\n" if lin
es else "")


def atomic_write_text(path: str
, text: str) -> None:
    directory = os.path
.dirname(os.path.abspath(path))
    os.makedi
rs(directory, exist_ok=True)
    temp_path = 
f"{path}.tmp-{os.getpid()}"
    with open(tem
p_path, "w", encoding="utf-8", newline="\n") 
as handle:
        handle.write(text)
    os.
replace(temp_path, path)


def write_outputs(

    data: dict[str, Any], cfg: Config, edge_
hosts: list[str]
) -> tuple[str, str, str, st
r]:
    os.makedirs(cfg.public_dir, exist_ok=
True)
    data_path = os.path.join(cfg.public
_dir, "data.json")
    html_path = os.path.jo
in(cfg.public_dir, "index.html")
    nodes_pa
th = os.path.join(cfg.public_dir, "nodes.txt"
)

    nodes_text = build_nodes_text(data, ed
ge_hosts, cfg)
    data["stats"]["exported_no
des"] = len([line for line in nodes_text.spli
tlines() if line.strip()])

    atomic_write_
text(data_path, json.dumps(data, ensure_ascii
=False, separators=(",", ":")))

    if os.pa
th.exists(cfg.template_html):
        with op
en(cfg.template_html, "r", encoding="utf-8") 
as handle:
            html = handle.read()
 
   else:
        html = (
            "<!doct
ype html><html><head><meta charset='utf-8'><t
itle>VPN Gate SSTP</title></head>"
          
  "<body><h1>VPN Gate SSTP 节点</h1><pre id
='out'>加载中…</pre></body>"
           
 "<script>fetch('data.json').then(r=>r.json()
)"
            ".then(d=>out.textContent=JSON
.stringify(d.stats,null,2))"
            ".ca
tch(e=>out.textContent='加载失败: '+e)</s
cript></html>"
        )
    atomic_write_tex
t(html_path, html)
    atomic_write_text(node
s_path, nodes_text)
    return data_path, htm
l_path, nodes_path, nodes_text


def write_st
ep_summary(data: dict[str, Any], nodes_count:
 int, cfg: Config) -> None:
    summary_path 
= os.environ.get("GITHUB_STEP_SUMMARY", "").s
trip()
    if not summary_path:
        retur
n
    stats = data["stats"]
    worker_reqs =
 stats.get("worker_requests", 0)
    quota_pc
t = (worker_reqs / CF_FREE_DAILY_REQUESTS) * 
100
    rows = [
        "| 指标 | 数值 |
\n| :--- | ---: |\n",
        f"| 原始节�
� | {stats['raw_nodes']} |\n",
        f"| SS
TP 候选 | {stats['sstp_nodes']} |\n",
     
   f"| 已检测 | {stats['checked']} |\n",
 
       f"| 可用出口 | {stats['success']} 
|\n",
        f"| 失败 | {stats['failed']}�
��Worker 异常 {stats['worker_errors']}）|\
n",
        f"| Worker 请求消耗 | {worker
_reqs}（占免费日额 {quota_pct:.2f}%）|
\n",
        f"| 国家/地区 | {stats['coun
tries']} |\n",
        f"| 住宅 / 机房 / 
未知 | {stats['residential_est']} / {stats[
'datacenter_est']} / {stats['unknown_est']} |
\n",
        f"| 活跃优选入口 | {stats.
get('edge_alive', 0)} / {stats.get('edge_tota
l', 0)} |\n",
        f"| 订阅输出行数 
| {nodes_count} |\n",
        f"| 用时 | {d
ata['duration_s']}s |\n",
        f"| 数据�
�� | {data['source']} |\n",
    ]
    top = s
orted(data["countries"].values(), key=lambda 
g: -g["count"])[:5]
    if top:
        rows.
append("\n**节点最多的 5 个国家/地�
�**\n\n| 国家/地区 | 数量 | 住宅 |\n|
 :--- | ---: | ---: |\n")
        for group i
n top:
            rows.append(f"| {group['na
me']}（{group['code']}）| {group['count']} 
| {group['residential']} |\n")
    rows.appen
d(f"\n订阅地址：`{cfg.nodes_url}`\n")
  
  with open(summary_path, "a", encoding="utf-
8") as handle:
        handle.write("".join(r
ows))


# -----------------------------------
----------------------------------------
# ma
in
# ----------------------------------------
-----------------------------------
def _disp
lay_path(path: str) -> str:
    try:
        
return os.path.relpath(path, REPO_DIR)
    ex
cept ValueError:
        return path


def ma
in() -> None:
    started = time.time()
    t
ry:
        cfg = Config.load()
    except Co
nfigError as exc:
        die("配置", str(e
xc))

    # 外部抓取用带重试会话；
Worker 检测关闭底层自动重试，严�
�控制免费额度消耗
    api_session = m
ake_session(pool_size=8, retries=2)
    worke
r_session = make_session(pool_size=cfg.concur
rency, retries=0)

    log("CONFIG", f"检测
地址: {cfg.worker_base.rsplit('?', 1)[0]}?s
stp=***")
    log(
        "CONFIG",
        
f"并发 {cfg.concurrency}, 重试 {cfg.check
_retries}, 单节点超时 {cfg.check_timeout
}s, "
        f"检测上限 {cfg.max_check_n
odes or '不限'}, 优质节点入口倍数 x
{cfg.edge_per_node}",
    )

    rows, source
 = fetch_vpngate(cfg, api_session)
    raw_co
unt = len(rows)
    if raw_count == 0:
      
  die("VPN GATE", "VPN Gate 返回 0 个原�
�节点，拒绝生成空结果")

    sstp_n
odes = to_sstp_nodes(rows)
    sstp_count = l
en(sstp_nodes)
    if sstp_count == 0:
      
  die("VPN GATE", f"从 {raw_count} 个原始
节点中没有解析出任何 SSTP(TCP) 节�
��")

    unique_nodes = prioritize(dedupe_no
des(sstp_nodes))
    total_unique = len(uniqu
e_nodes)
    if cfg.max_check_nodes > 0 and t
otal_unique > cfg.max_check_nodes:
        un
ique_nodes = unique_nodes[: cfg.max_check_nod
es]
        log(
            "VPN GATE",
    
        f"合并原始节点 {raw_count}, SST
P {sstp_count}, 双重去重后 {total_unique
} "
            f"(按额度上限截取前 {
len(unique_nodes)} 个优质候选)",
       
 )
    else:
        log("VPN GATE", f"合并
原始节点 {raw_count}, SSTP {sstp_count}, 
双重去重后 {total_unique}")

    log("CL
OUDFLARE WORKER", f"提交检测: {len(unique
_nodes)}")

    check_started = time.time()
 
   results, timed_out = check_all(unique_node
s, worker_session, cfg)
    elapsed = time.ti
me() - check_started

    success = [r for r 
in results if r.get("success")]
    failed = 
[r for r in results if not r.get("success")]

    worker_errors = [r for r in failed if r.g
et("worker_error")]
    worker_requests = sum
(int(r.get("attempts") or 0) for r in results
)
    quota_pct = (worker_requests / CF_FREE_
DAILY_REQUESTS) * 100

    log(
        "CLOU
DFLARE WORKER",
        f"成功 {len(success
)}, 失败 {len(failed)}（Worker 异常 {len
(worker_errors)}）, "
        f"实际消耗
 Worker 请求 {worker_requests} 次（占免
费日额 {quota_pct:.2f}%）, 用时 {elapse
d:.1f}s",
    )

    if unique_nodes and not 
success and len(worker_errors) == len(unique_
nodes):
        die("CLOUDFLARE WORKER", "检
测 Worker 全部请求异常，本次不发�
��（保留上一次产物）")

    if uniqu
e_nodes and not success:
        die("RESULT"
, "所有节点检测失败，本次不发布
（保留上一次产物）")

    ratio = le
n(success) / len(unique_nodes) if unique_node
s else 0.0
    if cfg.min_success_ratio > 0 a
nd ratio < cfg.min_success_ratio:
        die
(
            "RESULT",
            f"成功�
�� {ratio:.1%} 低于阈值 {cfg.min_success_
ratio:.1%}，"
            "本次不发布�
�保留上一次产物）；确认无误可�
�低 MIN_SUCCESS_RATIO",
        )

    edge_
hosts, edge_total = resolve_edge_hosts(cfg, a
pi_session)
    edge_alive = len(edge_hosts)


    worker_host = urlsplit(cfg.worker_base).
netloc or "unknown"
    data = build_outputs(

        results=results,
        raw_count=r
aw_count,
        sstp_count=sstp_count,
    
    source=source,
        worker_host=worker
_host,
        duration_s=time.time() - start
ed,
        timed_out=timed_out,
        edge
_total=edge_total,
        edge_alive=edge_al
ive,
        worker_requests=worker_requests,

    )

    data_path, html_path, nodes_path,
 nodes_text = write_outputs(data, cfg, edge_h
osts)
    nodes_count = len([line for line in
 nodes_text.splitlines() if line.strip()])
  
  log("RESULT", f"可用出口 {data['stats']
['success']}, 国家/地区 {data['stats']['c
ountries']}, nodes.txt {nodes_count} 行")
  
  log("WEBSITE", f"生成 {_display_path(data
_path)}")
    log("WEBSITE", f"生成 {_displ
ay_path(html_path)}")
    log("WEBSITE", f"�
�成 {_display_path(nodes_path)}")
    log("U
SAGE", f"把 {cfg.nodes_url} 填入 edgetunne
l 后台「自定义优选 IP」")
    write_
step_summary(data, nodes_count, cfg)
    log(
"WEBSITE", "完成（GitHub Pages 部署由 w
orkflow 执行）")


if __name__ == "__main_
_":
    try:
        main()
    except System
Exit:
        raise
    except KeyboardInterr
upt:
        die("INTERRUPT", "已被中断")

    except Exception as exc:  # noqa: BLE001

        die("FATAL", f"程序异常: {type(e
xc).__name__}: {exc}")


