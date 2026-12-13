import base64
import json
import threading
fr
om http.server import BaseHTTPRequestHandler,
 HTTPServer
from urllib.parse import urlsplit


import pytest

import vpngate

HEADER = (
 
   "#HostName,IP,Score,Ping,Speed,CountryLong
,CountryShort,NumVpnSessions,Uptime,"
    "To
talUsers,TotalTraffic,LogType,Operator,Messag
e,OpenVPN_ConfigData_Base64"
)


def b64(text
: str) -> str:
    return base64.b64encode(te
xt.encode("utf-8")).decode("ascii")


def mak
e_csv() -> str:
    tcp = b64("proto tcp\nrem
ote 203.0.113.9 443\n")
    udp = b64("proto 
udp\nremote 203.0.113.10 1194\n")
    return 
"\n".join(
        [
            "*",
       
     HEADER,
            f"public-vpn-1,203.0
.113.9,1000,12,1000000,Japan,JP,1,1,1,1,2week
s,op,,{tcp}",
            f"public-vpn-2,203.
0.113.10,900,80,1000000,Japan,JP,1,1,1,1,2wee
ks,op,,{udp}",
            "*",
        ]
   
 )


CHECK_OK = {
    "success": True,
    "r
esponseTime": 120,
    "colo": "NRT",
    "ex
it": {
        "ip": "198.51.100.7",
        
"country": "Japan",
        "country_code": "
JP",
        "city": "Tokyo",
        "contin
ent": "AS",
        "asn": {"asn": 1234, "nam
e": "NTT", "org": "NTT EAST"},
        "is_da
tacenter": False,
    },
}

CHECK_FAIL = {"su
ccess": False, "error": "sstp handshake timeo
ut"}


def build_handler(routes: dict[str, tu
ple[int, bytes, str]]) -> type[BaseHTTPReques
tHandler]:
    class Handler(BaseHTTPRequestH
andler):
        def do_GET(self):  # noqa: N
802 - http.server 接口
            path = u
rlsplit(self.path).path
            if path n
ot in routes:
                self.send_respo
nse(404)
                self.end_headers()
 
               return
            status, bod
y, ctype = routes[path]
            self.send
_response(status)
            self.send_heade
r("Content-Type", ctype)
            self.sen
d_header("Content-Length", str(len(body)))
  
          self.end_headers()
            self
.wfile.write(body)

        def log_message(s
elf, *args):  # noqa: A003 - 静默
         
   pass

    return Handler


@pytest.fixture

def server():
    servers: list[HTTPServer] 
= []

    def start(csv_body: str, payload: d
ict, extra_routes: dict[str, tuple[int, bytes
, str]] | None = None) -> str:
        routes
: dict[str, tuple[int, bytes, str]] = {
     
       "/api": (200, csv_body.encode("utf-8")
, "text/plain; charset=utf-8"),
            "
/check": (200, json.dumps(payload).encode("ut
f-8"), "application/json"),
        }
       
 if extra_routes:
            routes.update(e
xtra_routes)
        httpd = HTTPServer(("127
.0.0.1", 0), build_handler(routes))
        t
hreading.Thread(target=httpd.serve_forever, d
aemon=True).start()
        servers.append(ht
tpd)
        return f"http://127.0.0.1:{httpd
.server_address[1]}"

    yield start
    for
 httpd in servers:
        httpd.shutdown()
 
       httpd.server_close()


def prepare_env
(monkeypatch, base: str, public_dir, **extra)
:
    monkeypatch.setenv("VPNGATE_API", f"{ba
se}/api")
    monkeypatch.setenv("VPNGATE_MIR
ROR", "")
    monkeypatch.setenv("VPNGATE_EXT
RA_MIRRORS", "")
    monkeypatch.setenv("MERG
E_MIRROR", "0")
    monkeypatch.setenv("PROBE
_EDGES", "0")
    monkeypatch.setenv("CHECK_R
ETRIES", "0")
    monkeypatch.setenv("CHECK_W
ORKER", f"{base}/check?sstp=vpn:vpn@")
    mo
nkeypatch.setenv("PUBLIC_DIR", str(public_dir
))
    monkeypatch.setenv("OPTIMAL_API", "")

    monkeypatch.setenv("EDGE_HOSTS", "edge.ex
ample.com:443")
    monkeypatch.setenv("CHECK
_CONCURRENCY", "2")
    monkeypatch.setenv("C
HECK_TIMEOUT", "5")
    monkeypatch.setenv("C
HECK_DEADLINE", "60")
    monkeypatch.setenv(
"HTTP_TIMEOUT", "5")
    monkeypatch.setenv("
GITHUB_REPOSITORY", "owner/repo")
    for key
, value in extra.items():
        monkeypatch
.setenv(key, value)
    for key in ("DOMAIN",
 "MAX_CHECK_NODES", "MIN_SUCCESS_RATIO", "EDG
E_PER_NODE"):
        if key not in extra:
  
          monkeypatch.delenv(key, raising=Fal
se)


def test_main_generates_all_artifacts(s
erver, monkeypatch, tmp_path):
    base = ser
ver(make_csv(), CHECK_OK)
    prepare_env(mon
keypatch, base, tmp_path / "public")

    vpn
gate.main()

    data = json.loads((tmp_path 
/ "public" / "data.json").read_text(encoding=
"utf-8"))
    assert data["schema_version"] =
= 1
    assert data["stats"]["raw_nodes"] == 
2
    assert data["stats"]["sstp_nodes"] == 1

    assert data["stats"]["success"] == 1
   
 assert data["countries"]["JP"]["count"] == 1

    assert data["countries"]["JP"]["nodes"][
0]["residential"] == "residential"
    assert
 data["worker_host"].startswith("127.0.0.1")


    nodes_text = (tmp_path / "public" / "nod
es.txt").read_text(encoding="utf-8")
    asse
rt nodes_text.strip() == (
        "edge.exam
ple.com:443#日本-住宅-01$sstp://vpn:vpn@p
ublic-vpn-1.opengw.net:443"
    )

    html =
 (tmp_path / "public" / "index.html").read_te
xt(encoding="utf-8")
    assert "VPN Gate SST
P" in html


def test_main_refuses_to_publish
_when_all_checks_fail(server, monkeypatch, tm
p_path):
    base = server(make_csv(), CHECK_
FAIL)
    public_dir = tmp_path / "public"
  
  prepare_env(monkeypatch, base, public_dir)


    with pytest.raises(SystemExit) as excinf
o:
        vpngate.main()

    assert excinfo
.value.code == 2
    assert not (public_dir /
 "data.json").exists()
    assert not (public
_dir / "nodes.txt").exists()


def test_main_
fails_fast_without_worker_config(server, monk
eypatch, tmp_path):
    base = server(make_cs
v(), CHECK_OK)
    prepare_env(monkeypatch, b
ase, tmp_path / "public")
    monkeypatch.del
env("CHECK_WORKER", raising=False)

    with 
pytest.raises(SystemExit) as excinfo:
       
 vpngate.main()

    assert excinfo.value.cod
e == 2
    assert not (tmp_path / "public").e
xists()


def test_derive_nodes_url_uses_gith
ub_repository(monkeypatch):
    monkeypatch.s
etenv("GITHUB_REPOSITORY", "someone/gate")
  
  monkeypatch.delenv("NODES_URL", raising=Fal
se)
    assert vpngate.derive_nodes_url() == 
"https://someone.github.io/gate/nodes.txt"



def test_main_merges_multiple_mirrors_and_exp
orts_multi_edge(server, monkeypatch, tmp_path
):
    tcp_dup = b64("proto tcp\nremote 203.0
.113.9 443\n")
    tcp_new_csv = b64("proto t
cp\nremote 203.0.113.20 443\n")
    tcp_new_j
son = b64("proto tcp\nremote 203.0.113.21 844
3\n")
    csv_mirror = "\n".join(
        [
 
           "*",
            HEADER,
         
   f"dup-alias,203.0.113.9,999,20,1000000,Jap
an,JP,1,1,1,1,2weeks,op,,{tcp_dup}",
        
    f"public-vpn-3,203.0.113.20,800,30,100000
0,Japan,JP,1,1,1,1,2weeks,op,,{tcp_new_csv}",

        ]
    )
    json_mirror = json.dumps
(
        [
            {
                "se
rvers": [
                    {
             
           "hostname": "public-vpn-4",
      
                  "ip": "203.0.113.21",
     
                   "countrylong": "Japan",
  
                      "countryshort": "JP",
 
                       "ping": "40",
        
                "score": "700",
             
           "openvpn_configdata_base64": tcp_n
ew_json,
                    }
              
  ]
            }
        ]
    )
    base = 
server(
        make_csv(),
        CHECK_OK,

        extra_routes={
            "/mirror.
csv": (200, csv_mirror.encode("utf-8"), "text
/plain"),
            "/mirror.json": (200, j
son_mirror.encode("utf-8"), "application/json
"),
            "/broken": (500, b"boom", "te
xt/plain"),
        },
    )
    prepare_env(

        monkeypatch,
        base,
        t
mp_path / "public",
        MERGE_MIRROR="1",

        VPNGATE_EXTRA_MIRRORS=f"{base}/mirro
r.csv,{base}/broken",
        VPNGATE_MIRROR=
f"{base}/mirror.json",
        EDGE_HOSTS="ed
ge1.example.com:443,edge2.example.com:8443",

        EDGE_PER_NODE="2",
    )

    vpngate
.main()

    data = json.loads((tmp_path / "p
ublic" / "data.json").read_text(encoding="utf
-8"))
    assert data["stats"]["raw_nodes"] =
= 5
    assert data["stats"]["sstp_nodes"] ==
 4
    # 203.0.113.9:443 去重后只保留 3
 个独立节点
    assert data["stats"]["ch
ecked"] == 3
    assert data["stats"]["succes
s"] == 3
    assert data["stats"]["exported_n
odes"] == 6
    assert "2 mirrors" in data["s
ource"]

    lines = (tmp_path / "public" / "
nodes.txt").read_text(encoding="utf-8").strip
().splitlines()
    assert len(lines) == 6
  
  assert "public-vpn-1.opengw.net:443" in lin
es[0]
    assert "public-vpn-3.opengw.net:443
" in lines[2]
    assert "public-vpn-4.opengw
.net:8443" in lines[4]


