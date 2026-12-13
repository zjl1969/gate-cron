import base64

import pytest

import vpngate

from vpngate import ConfigError, Node


def b
64(text: str) -> str:
    return base64.b64en
code(text.encode("utf-8")).decode("ascii")



def make_config(**overrides):
    values = di
ct(
        vpngate_api="http://example.inval
id/api",
        vpngate_mirror="https://exam
ple.invalid/mirror.json",
        worker_base
="https://worker.example.com/check?sstp=vpn:v
pn@",
        concurrency=4,
        check_ti
meout=5.0,
        deadline_s=60.0,
        h
ttp_timeout=5.0,
        max_check_nodes=0,
 
       public_dir="/tmp/public",
        temp
late_html="/tmp/index.html",
        edge_hos
ts=("a.example.com:443", "b.example.com:443")
,
        optimal_api="",
        nodes_url="
https://owner.github.io/repo/nodes.txt",
    
    min_success_ratio=0.0,
        max_reside
ntial_per_country=20,
        max_datacenter_
per_country=10,
    )
    values.update(overr
ides)
    return vpngate.Config(**values)


#
 --------------------------------------------
-------------------------------
# 配置归�
�化
# --------------------------------------
-------------------------------------
def tes
t_normalize_worker_full_url_kept():
    url =
 "https://abc.workers.dev/check?sstp=vpn:vpn@
"
    assert vpngate.normalize_worker_base(ur
l) == url


def test_normalize_worker_bare_ho
st():
    assert (
        vpngate.normalize_
worker_base("abc.workers.dev")
        == "ht
tps://abc.workers.dev/check?sstp=vpn:vpn@"
  
  )


def test_normalize_worker_missing_query
():
    assert (
        vpngate.normalize_wo
rker_base("https://abc.workers.dev/check")
  
      == "https://abc.workers.dev/check?sstp=
vpn:vpn@"
    )


def test_normalize_worker_i
ncomplete_sstp_value():
    result = vpngate.
normalize_worker_base("https://abc.workers.de
v/check?sstp=")
    assert result.endswith("s
stp=vpn:vpn@")


def test_normalize_worker_pl
aceholder_raises():
    with pytest.raises(Co
nfigError):
        vpngate.normalize_worker_
base("https://你的域名/check?sstp=vpn:vpn
@")
    with pytest.raises(ConfigError):
    
    vpngate.normalize_worker_base("https://YO
UR_GITHUB_USERNAME.github.io")


def test_nor
malize_worker_query_without_path():
    asser
t (
        vpngate.normalize_worker_base("ht
tps://abc.workers.dev?sstp=vpn:vpn@")
       
 == "https://abc.workers.dev/check?sstp=vpn:v
pn@"
    )


def test_normalize_worker_empty_
raises():
    with pytest.raises(ConfigError)
:
        vpngate.normalize_worker_base("")



# ------------------------------------------
---------------------------------
# 端点归
一化（含 IPv6）
# ----------------------
---------------------------------------------
--------
@pytest.mark.parametrize(
    "raw,e
xpected",
    [
        ("1.2.3.4:443", "1.2.
3.4:443"),
        ("example.com", "example.c
om:443"),
        ("example.com:8443", "examp
le.com:8443"),
        ("2001:db8::1", "[2001
:db8::1]:443"),
        ("[2001:db8::1]:8443"
, "[2001:db8::1]:8443"),
        ("1.2.3.4:44
3#备注", "1.2.3.4:443"),
        ("1.2.3.4:
99999", None),
        ("", None),
        ("
bad host", None),
    ],
)
def test_normalize
_endpoint(raw, expected):
    assert vpngate.
normalize_endpoint(raw) == expected


def tes
t_parse_edge_hosts_dedupes_and_skips_invalid(
):
    result = vpngate.parse_edge_hosts("a.c
om:443, a.com:443, b.com:8443, bad host")
   
 assert result == ["a.com:443", "b.com:8443"]



@pytest.mark.parametrize(
    "endpoint,ex
pected",
    [
        ("a.example.com:443", 
("a.example.com", 443)),
        ("a.example.
com:8443", ("a.example.com", 8443)),
        
("[2001:db8::1]:8443", ("2001:db8::1", 8443))
,
        ("onlyhost", ("onlyhost", 443)),
  
  ],
)
def test_split_host_port(endpoint, exp
ected):
    assert vpngate.split_host_port(en
dpoint) == expected


# ---------------------
---------------------------------------------
---------
# CSV / 镜像解析
# ------------
---------------------------------------------
------------------
HEADER = (
    "#HostName,
IP,Score,Ping,Speed,CountryLong,CountryShort,
NumVpnSessions,Uptime,"
    "TotalUsers,Total
Traffic,LogType,Operator,Message,OpenVPN_Conf
igData_Base64"
)


def test_parse_csv_reads_h
eader_and_skips_star_rows():
    tcp_config =
 b64("proto tcp\nremote 219.100.37.153 443\n"
)
    udp_config = b64("proto udp\nremote 219
.100.37.154 1194\n")
    text = "\n".join(
  
      [
            "*",
            HEADER,

            f"public-vpn-153,219.100.37.153,1
23456,45,1000000,Japan,JP,10,100,100,100,2wee
ks,op,,{tcp_config}",
            "*",
      
      f"public-vpn-154,219.100.37.154,999,80,
1000000,Japan,JP,1,1,1,1,2weeks,op,,{udp_conf
ig}",
            "#",
        ]
    )
    ro
ws = vpngate.parse_csv(text)
    assert len(r
ows) == 2
    assert rows[0]["host"] == "publ
ic-vpn-153"
    assert rows[0]["country_short
"] == "JP"
    assert rows[0]["ping"] == 45


    nodes = vpngate.to_sstp_nodes(rows)
    a
ssert len(nodes) == 1
    assert nodes[0].hos
t == "public-vpn-153.opengw.net"
    assert n
odes[0].port == 443


def test_to_sstp_nodes_
keeps_full_domain_and_skips_missing_proto():

    rows = [
        {
            "host": "p
ublic-vpn-9.vpngate.net",
            "ip": "
1.1.1.1",
            "country_long": "Japan"
,
            "country_short": "JP",
        
    "config_b64": b64("remote 1.1.1.1 443\n")
,
        },
        {
            "host": "p
ublic-vpn-10",
            "ip": "1.1.1.2",
 
           "country_long": "Japan",
         
   "country_short": "JP",
            "config
_b64": b64("proto tcp\nremote 1.1.1.2 443\n")
,
        },
    ]
    nodes = vpngate.to_sst
p_nodes(rows)
    assert len(nodes) == 1
    
assert nodes[0].host == "public-vpn-10.opengw
.net"


def test_parse_mirror_json_reads_serv
ers():
    data = [
        {
            "se
rvers": [
                {
                 
   "hostname": "public-vpn-1",
              
      "ip": "1.1.1.1",
                    "c
ountrylong": "Japan",
                    "co
untryshort": "JP",
                    "ping"
: "12",
                    "score": "999",
 
                   "openvpn_configdata_base64
": b64("proto tcp\nremote 1.1.1.1 443\n"),
  
              }
            ]
        },
    
    1700000000000,
    ]
    rows = vpngate.p
arse_mirror_json(data)
    assert len(rows) =
= 1
    assert rows[0]["ping"] == 12
    asse
rt vpngate.to_sstp_nodes(rows)[0].port == 443



# ----------------------------------------
-----------------------------------
# 去重 
/ 排序 / 分类
# -------------------------
---------------------------------------------
-----
def test_dedupe_and_prioritize():
    n
odes = [
        Node("b.opengw.net", 443, "1
.1.1.2", "Japan", "JP", ping=100, score=1),
 
       Node("a.opengw.net", 443, "1.1.1.1", "
Japan", "JP", ping=None, score=5),
        No
de("b.opengw.net", 443, "1.1.1.2", "Japan", "
JP", ping=100, score=1),
        Node("b-alia
s.opengw.net", 443, "1.1.1.2", "Japan", "JP",
 ping=99, score=9),
        Node("c.opengw.ne
t", 443, "1.1.1.3", "Japan", "JP", ping=20, s
core=3),
    ]
    unique = vpngate.dedupe_no
des(nodes)
    assert len(unique) == 3
    or
dered = vpngate.prioritize(unique)
    assert
 [n.host for n in ordered] == ["c.opengw.net"
, "b.opengw.net", "a.opengw.net"]


def test_
classify_prefers_worker_flag():
    assert vp
ngate.classify_network("GOOGLE LLC", False) =
= "residential"
    assert vpngate.classify_n
etwork("NTT EAST", True) == "datacenter"
    
assert vpngate.classify_network("", None) == 
"unknown"


def test_classify_falls_back_to_o
rg_keywords():
    assert vpngate.classify_ne
twork("Google LLC", None) == "datacenter"
   
 assert vpngate.classify_network("NTT EAST", 
None) == "residential"
    assert vpngate.cla
ssify_network(None, None) == "unknown"


# --
---------------------------------------------
----------------------------
# 产物
# -----
---------------------------------------------
-------------------------
def sample_data():

    return {
        "countries": {
         
   "JP": {
                "code": "JP",
    
            "name": "日本",
               
 "count": 3,
                "residential": 2
,
                "datacenter": 1,
          
      "unknown": 0,
                "nodes": 
[
                    {"host": "a.opengw.net"
, "port": 443, "residential": "residential", 
"latency_ms": 30},
                    {"host
": "b.opengw.net", "port": 443, "residential"
: "residential", "latency_ms": 50},
         
           {"host": "c.opengw.net", "port": 4
43, "residential": "datacenter", "latency_ms"
: 10},
                ],
            }
     
   }
    }


def test_build_nodes_text_caps_a
nd_formats():
    cfg = make_config(max_resid
ential_per_country=1, max_datacenter_per_coun
try=1)
    text = vpngate.build_nodes_text(sa
mple_data(), ["a.example.com:443"], cfg)
    
lines = text.strip().splitlines()
    assert 
len(lines) == 2
    assert lines[0].startswit
h("a.example.com:443#日本-住宅-01$sstp://
vpn:vpn@a.opengw.net:443")
    assert lines[1
].startswith("a.example.com:443#日本-机房
-01$sstp://vpn:vpn@c.opengw.net:443")


def t
est_build_nodes_text_sanitizes_remark_and_ded
upes_links():
    data = {"countries": {"XX":
 {"code": "XX", "name": "Bad#Name$X", "nodes"
: [
        {"host": "a.opengw.net", "port": 
443, "residential": "unknown", "latency_ms": 
5},
        {"host": "a.opengw.net", "port": 
443, "residential": "unknown", "latency_ms": 
5},
    ]}}}
    cfg = make_config(edge_per_n
ode=1)
    text = vpngate.build_nodes_text(da
ta, ["edge.example.com:443"], cfg)
    lines 
= text.strip().splitlines()
    assert len(li
nes) == 1
    assert "#" in lines[0]
    rema
rk = lines[0].split("#", 1)[1].split("$", 1)[
0]
    assert "#" not in remark and "$" not i
n remark


def test_build_nodes_text_multi_ed
ge_for_residential_and_fast():
    data = {
 
       "countries": {
            "JP": {
   
             "code": "JP",
                "n
ame": "日本",
                "count": 3,
 
               "nodes": [
                   
 {"host": "res.opengw.net", "port": 443, "res
idential": "residential", "latency_ms": 2000}
,
                    {"host": "fast-dc.openg
w.net", "port": 443, "residential": "datacent
er", "latency_ms": 200},
                    
{"host": "slow-dc.opengw.net", "port": 443, "
residential": "datacenter", "latency_ms": 200
0},
                ],
            }
        
}
    }
    cfg = make_config(edge_per_node=2
, fast_latency_ms=1500)
    edges = ["e1.exam
ple.com:443", "e2.example.com:8443", "e3.exam
ple.com:443"]
    lines = vpngate.build_nodes
_text(data, edges, cfg).strip().splitlines()

    assert len(lines) == 5
    assert lines[0
].startswith("e1.example.com:443#日本-住�
�-01-线1$sstp://vpn:vpn@res.opengw.net:443")

    assert lines[1].startswith("e2.example.c
om:8443#日本-住宅-01-线2$sstp://vpn:vpn@
res.opengw.net:443")
    assert lines[2].star
tswith("e3.example.com:443#日本-机房-01-�
��1$sstp://vpn:vpn@fast-dc.opengw.net:443")
 
   assert lines[3].startswith("e1.example.com
:443#日本-机房-01-线2$sstp://vpn:vpn@fas
t-dc.opengw.net:443")
    assert lines[4].sta
rtswith("e2.example.com:8443#日本-机房-02
$sstp://vpn:vpn@slow-dc.opengw.net:443")


de
f test_check_one_retries_and_recovers(monkeyp
atch):
    calls = {"count": 0}
    node = No
de("a.opengw.net", 443, "1.1.1.1", "Japan", "
JP")

    def fake_once(*args, **kwargs):
   
     calls["count"] += 1
        if calls["co
unt"] == 1:
            return {"success": Fa
lse, "error": "timeout"}
        return {"suc
cess": True, "latency_ms": 80}

    monkeypat
ch.setattr(vpngate, "_check_once", fake_once)

    res = vpngate.check_one(node, None, "htt
ps://w.example/check?sstp=vpn:vpn@", 5.0, ret
ries=1, retry_delay=0.0)
    assert res["succ
ess"] is True
    assert calls["count"] == 2



def test_probe_edge_hosts_sorts_and_interle
aves(monkeypatch):
    mapping = {
        "s
low.443:443": ("slow.443:443", 443, True, 300
),
        "fast.443:443": ("fast.443:443", 4
43, True, 40),
        "dead.443:443": ("dead
.443:443", 443, False, None),
        "fast.8
443:8443": ("fast.8443:8443", 8443, True, 50)
,
        "slow.8443:8443": ("slow.8443:8443"
, 8443, True, 200),
    }
    monkeypatch.set
attr(vpngate, "probe_one_edge", lambda ep, ti
meout: mapping[ep])
    result = vpngate.prob
e_edge_hosts(list(mapping.keys()), 2.0)
    a
ssert result == ["fast.443:443", "fast.8443:8
443", "slow.443:443", "slow.8443:8443"]


def
 test_probe_one_edge_validates_cf_trace_and_r
ejects_403(monkeypatch):
    class FakeSock:

        def __init__(self, payload: bytes):
 
           self._payload = payload
          
  self._sent = b""
            self._done = F
alse

        def settimeout(self, _):
      
      pass

        def sendall(self, data: b
ytes):
            self._sent += data

      
  def recv(self, _):
            if self._don
e:
                return b""
            sel
f._done = True
            return self._paylo
ad

        def __enter__(self):
            
return self

        def __exit__(self, *args
):
            return False

    sent_hosts =
 []

    def make_conn(payload: bytes):
     
   def _conn(addr, timeout=None):
           
 sock = FakeSock(payload)
            orig_se
ndall = sock.sendall

            def capture
(data: bytes):
                orig_sendall(d
ata)
                sent_hosts.append((addr,
 data.decode("ascii", "ignore")))

          
  sock.sendall = capture
            return s
ock

        return _conn

    monkeypatch.se
tattr(vpngate.socket, "create_connection", ma
ke_conn(b"HTTP/1.1 200 OK\r\nserver: cloudfla
re\r\n\r\nh=1\ncolo=NRT\n"))
    ep, port, ok
, ms = vpngate.probe_one_edge("104.16.132.229
:80", 2.0)
    assert ok is True and port == 
80 and ms is not None
    assert "Host: cloud
flare.com" in sent_hosts[-1][1]

    monkeypa
tch.setattr(vpngate.socket, "create_connectio
n", make_conn(b"HTTP/1.1 403 Forbidden\r\nser
ver: cloudflare\r\ncf-ray: abc\r\n\r\nblocked
"))
    _, _, ok_403, _ = vpngate.probe_one_e
dge("blocked.example.com:80", 2.0)
    assert
 ok_403 is False
    assert "Host: blocked.ex
ample.com" in sent_hosts[-1][1]


def test_bu
ild_nodes_text_requires_edge_pool():
    with
 pytest.raises(ConfigError):
        vpngate.
build_nodes_text(sample_data(), [], make_conf
ig())


def test_build_outputs_stats_and_coun
try_grouping():
    results = [
        {"hos
t": "a.opengw.net", "port": 443, "success": T
rue, "country": "Japan", "country_code": "JP"
,
         "residential": "residential", "lat
ency_ms": 40, "worker_error": False},
       
 {"host": "b.opengw.net", "port": 443, "succe
ss": True, "country": "Japan", "country_code"
: "JP",
         "residential": "datacenter",
 "latency_ms": 10, "worker_error": False},
  
      {"host": "c.opengw.net", "port": 443, "
success": False, "country": "Japan", "country
_code": "JP",
         "residential": "unknow
n", "latency_ms": None, "worker_error": True}
,
    ]
    data = vpngate.build_outputs(
   
     results=results,
        raw_count=10,
 
       sstp_count=8,
        source="vpngate.
net/api/iphone",
        worker_host="worker.
example.com",
        duration_s=12.34,
     
   timed_out=0,
    )
    assert data["schema
_version"] == vpngate.SCHEMA_VERSION
    asse
rt data["stats"]["success"] == 2
    assert d
ata["stats"]["failed"] == 1
    assert data["
stats"]["worker_errors"] == 1
    assert data
["stats"]["countries"] == 1
    group = data[
"countries"]["JP"]
    assert group["count"] 
== 2
    assert group["residential"] == 1
   
 assert group["datacenter"] == 1
    assert g
roup["nodes"][0]["host"] == "a.opengw.net"
  
  assert "available" not in data


def test_a
tomic_write_text(tmp_path):
    target = tmp_
path / "out" / "nodes.txt"
    vpngate.atomic
_write_text(str(target), "line1\nline2\n")
  
  assert target.read_text(encoding="utf-8") =
= "line1\nline2\n"
    assert list(target.par
ent.glob("*.tmp-*")) == []


