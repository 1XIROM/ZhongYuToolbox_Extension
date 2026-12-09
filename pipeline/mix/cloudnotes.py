"""School API session and HTTPS-only, separate object-storage transport."""
import base64
import ctypes
import datetime as dt
import hashlib
import hmac
import json
import os
import re
import time
from threading import Lock
from ctypes import wintypes
from email.utils import formatdate
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

CN = dt.timezone(dt.timedelta(hours=8))
CLAIM = "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/nameidentifier"

SCHOOL_DISCOVERY = "https://hagateway.zykj.org/api/discovery/"

import task_log
import task_deadline

class CloudError(RuntimeError):
    def __init__(self, message, status=None, *, diagnostic=None):
        super().__init__(message)
        self.status = status
        self.diagnostic = diagnostic


class AuthError(CloudError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def proxy_origin(variable):
    value = os.environ.get(variable, "").strip()
    if not value:
        return None
    try:
        u = urlsplit(value)
        port = u.port
    except ValueError:
        raise CloudError(f"{variable} has an invalid port") from None
    if (u.scheme not in ("http", "https") or not u.hostname or u.username or u.password
            or u.query or u.fragment or u.path not in ("", "/")):
        raise CloudError(f"{variable} must be an HTTP(S) proxy URL without credentials or path")
    return u._replace(path="", query="", fragment="").geturl()


def proxy_handler(variable):
    origin = proxy_origin(variable)
    return ProxyHandler({"http": origin, "https": origin} if origin else {})


def request(url, method="GET", body=None, headers=None, limit=32 << 20, timeout=90, *, proxy_variable="MIX_HTTP_PROXY"):
    path = urlsplit(url).path
    public_path = path if path.startswith(("/CloudNotes/api/", "/api/services/app/")) else "/[object-or-other]"
    with task_log.step("cloud_http", method=method, endpoint=public_path) as event:
        try:
            with build_opener(proxy_handler(proxy_variable), NoRedirect()).open(
                Request(url, data=body, headers=headers or {}, method=method), timeout=task_deadline.remaining(timeout)
            ) as response:
                event.update(status=response.status, request_id=task_log.request_id(response.headers))
                data = task_deadline.read(response, limit + 1)
        except HTTPError as exc:
            error = CloudError(f"{method} {public_path}: HTTP {exc.code}", exc.code)
            error.request_id = task_log.request_id(exc.headers)
            raise error from None
        except (URLError, OSError) as exc:
            cause = exc.reason if isinstance(exc, URLError) else exc
            if isinstance(cause, OSError):
                for key in ("errno", "winerror"):
                    code = getattr(cause, key, None)
                    if isinstance(code, int):
                        event[key] = code
            timed_out = isinstance(cause, TimeoutError)
            event["diagnostic"] = ("socket_timeout" if timed_out else
                                   "response_read_failed" if "status" in event else "connection_failed")
            task_deadline.remaining()
            detail = "network timeout" if timed_out else "response read failed" if "status" in event else "connection failed"
            raise CloudError(f"{method} {public_path}: {detail}") from None
        if len(data) > limit:
            raise CloudError("Response exceeds the size limit")
        return data


def https_origin(value):
    u = urlsplit(value)
    if (u.scheme != "https" or not u.hostname or u.username or u.password
            or u.query or u.fragment or u.path not in ("", "/")):
        raise AuthError("Use the trusted school's HTTPS API origin")
    return value.rstrip("/")


def discover_school(school_code):
    code = school_code.strip().lower()
    if not code or code in (".", "..") or any(c.isspace() or not c.isprintable() for c in code):
        raise AuthError("请输入与 Toolbox 相同的学校代码。")
    try:
        raw = request(SCHOOL_DISCOVERY + quote(code, safe=""), limit=64 << 10, timeout=15)
    except CloudError as exc:
        if exc.status in (400, 404):
            raise AuthError("找不到该学校，请检查学校代码。") from None
        raise AuthError(f"学校发现服务暂不可用（{exc}）。") from None
    try:
        info = json.loads(raw)
    except ValueError:
        raise AuthError("学校发现服务返回了无效数据。") from None
    server = info.get("server") if isinstance(info, dict) else None
    if not isinstance(server, str) or not server.strip():
        raise AuthError("学校发现服务未返回 API 地址，请检查学校代码。")
    server = server.strip().rstrip("/")
    if server.lower().startswith("http://"):
        raise AuthError("该校仅提供 HTTP 地址。请将 MIX_CLOUD_API_ORIGIN 设为你信任的 HTTPS 入口。")
    try:
        if not server.isascii() or any(c.isspace() or not c.isprintable() or c in "\\@?#%" for c in server):
            raise ValueError()
        origin = https_origin(server)
        urlsplit(origin).port  # Validate any explicit port before asking for credentials.
    except (ValueError, AuthError):
        raise AuthError("学校发现服务未返回有效的 HTTPS API 根地址。") from None
    return origin


def oss_url(url):
    u = urlsplit(url)
    if (u.scheme not in ("http", "https") or not re.fullmatch(
            r"(?:[a-z0-9-]+\.)+aliyuncs\.com", u.hostname or "")
            or u.username or u.password or u.port not in (None, 443) or u.fragment):
        raise CloudError("Unexpected cloud-note storage URL")
    return u._replace(scheme="https").geturl()


def codec_alphabet(value):
    if len(value) < 44 or not value.isascii() or not value.isprintable():
        raise AuthError("需要适用于授权环境的云笔记编码参数（MIX_CLOUD_CODEC_ALPHABET）。")
    return value


def codec(text, *, decode=False, now=None, alphabet=None):
    alphabet = codec_alphabet(alphabet if alphabet is not None else os.environ.get("MIX_CLOUD_CODEC_ALPHABET", ""))
    try:
        from Crypto.Cipher import AES
        from Crypto.Util.Padding import pad, unpad
    except ImportError:
        raise CloudError("Install dependencies: python -m pip install -r requirements.txt") from None
    ymd = (now or dt.datetime.now(CN)).astimezone(CN).date()
    y, m, d = ymd.year, ymd.month, ymd.day
    n = y * m * d % len(alphabet)
    key = chr((d * m * 33 + 33) % 94 + 33) + (alphabet[n:] + alphabet[:n])[:14] + alphabet[d + m]
    cipher = AES.new(key.encode("ascii"), AES.MODE_ECB)
    if decode:
        return unpad(cipher.decrypt(base64.b64decode(text, validate=True)), 16).decode()
    return base64.b64encode(cipher.encrypt(pad(text.encode(), 16))).decode("ascii")


def dpapi(data, *, decrypt=False):
    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]

    buf = ctypes.create_string_buffer(data)
    source, target = Blob(len(data), ctypes.addressof(buf)), Blob()
    crypt = ctypes.windll.crypt32
    func = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    func.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                     ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    func.restype = wintypes.BOOL
    free = ctypes.windll.kernel32.LocalFree
    free.argtypes = [ctypes.c_void_p]
    free.restype = ctypes.c_void_p
    if not func(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise AuthError("Windows 无法读取或保护账号凭据")
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        free(target.data)


def pack(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def save_secret(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(dpapi(pack(value)))
    tmp.replace(path)


def jwt(token):
    try:
        chunk = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(chunk + "=" * (-len(chunk) % 4)))
        if not isinstance(claims, dict):
            raise ValueError()
        return claims
    except (AttributeError, IndexError, ValueError):
        raise AuthError("Cloud API did not return a valid session token") from None


class CloudNotes:
    def __init__(self, path, *, read_only=True, secret=None, persist_login=True):
        self.auth_lock = Lock()
        self.path, self.read_only = path, read_only
        self.persist_login = persist_login
        if secret is None:
            if not path.exists():
                raise AuthError("请先用菜单 5 或 --setup 配置学校账号")
            try:
                secret = json.loads(dpapi(path.read_bytes(), decrypt=True))
            except (ValueError, OSError):
                raise AuthError("无法读取受保护的账号配置") from None
        self.secret = secret
        self.origin = https_origin(secret["origin"])
        self.token = secret.get("token", "")
        self.uid = str(secret.get("userId", ""))
        self.client_code = secret.get("clientCode", "")

    def http(self, path, body=None, *, session=None, timeout=90):
        headers = {"AppName": "WebClient", "AppVersion": "0", "Accept": "application/json"}
        if session is not None:
            token, code = session
            headers.update(Authorization="Bearer " + token, ClientCode=code)
        if body is not None:
            headers["Content-Type"] = "application/json; charset=UTF-8"
        raw = request(self.origin + path, "GET" if body is None else "POST",
                      body if isinstance(body, bytes) or body is None else pack(body), headers, timeout=timeout)
        try:
            result = json.loads(raw)
            if isinstance(result, dict):
                return result
        except ValueError:
            pass
        raise CloudError("Cloud API returned invalid JSON")

    def login(self, *, timeout=90):
        try:
            reply = self.http("/api/TokenAuth/Login", dict(userName=self.secret["userName"],
                              password=self.secret["password"], clientType=1), timeout=timeout)
        except CloudError as exc:
            if exc.status in (400, 401, 403):
                raise AuthError("登录被拒绝，请核对账号和密码，或在官方客户端完成验证") from None
            raise
        result = reply.get("result") or {}
        if (reply.get("success") is not True or str(result.get("roleType")) != "1"
                or not result.get("accessToken") or any(
                    result.get(key) for key in ("needSmsVerification", "needSmsVerify", "needChangePwd")
                )):
            raise AuthError("学生账号尚未完成登录，请在官方客户端完成验证")
        claims = jwt(result["accessToken"])
        uid = str(claims.get(CLAIM) or claims.get("sub") or "")
        if (not re.fullmatch(r"[A-Za-z0-9_-]+", uid) or (self.uid and uid != self.uid)
                or int(claims.get("exp") or 0) <= time.time()):
            raise AuthError("Cloud account identity or token expiry is invalid")
        self.token, self.uid = result["accessToken"], uid
        self.client_code = str(result.get("clientCode") or "")
        self.secret.update(token=self.token, clientCode=self.client_code, userId=self.uid)
        if self.persist_login:
            save_secret(self.path, self.secret)

    def call(self, path, body=None, *, retry_401=False, timeout=90):
        if self.read_only and body is not None:
            raise CloudError("Cloud writes are disabled")
        with self.auth_lock:
            if not self.token or not self.uid or int(jwt(self.token).get("exp") or 0) <= time.time() + 120:
                self.login(timeout=timeout)
            session = self.token, self.client_code
        try:
            return self.http(path, body, session=session, timeout=timeout)
        except CloudError as exc:
            if exc.status != 401:
                raise
            with self.auth_lock:
                if self.token == session[0]:
                    self.token = ""
                if not retry_401:
                    raise
                if not self.token:
                    self.login(timeout=timeout)
                session = self.token, self.client_code
            try:
                return self.http(path, body, session=session, timeout=timeout)
            except CloudError as second:
                if second.status == 401:
                    raise AuthError("Cloud API rejected the renewed session") from None
                raise

    def encode(self, text, *, decode=False):
        alphabet = self.secret.get("codecAlphabet")
        return codec(text, decode=decode, alphabet=alphabet)

    def notes_api(self, path, payload=None, *, timeout=90):
        body = self.encode(pack(payload).decode()).encode("ascii") if payload is not None else None
        reply = self.call("/CloudNotes/api/" + path, body, retry_401=body is None, timeout=timeout)
        if reply.get("code") != 0:
            code = reply.get("code")
            raise CloudError(f"CloudNotes business code {code if isinstance(code, int) else 'unknown'}")
        if body is not None:
            return None
        try:
            inner = json.loads(self.encode(reply["data"], decode=True))
        except (KeyError, ValueError, TypeError):
            raise CloudError("Cannot decode CloudNotes response; check clock and platform compatibility") from None
        if not isinstance(inner, dict) or str(inner.get("userId")) != self.uid:
            raise CloudError("CloudNotes identity mismatch")
        return inner

    def notes(self, *, timeout=90):
        values = self.notes_api("Notes/GetAll", timeout=timeout).get("noteList")
        if not isinstance(values, list):
            raise CloudError("Invalid cloud note list")
        return values

    def resources(self, fid):
        reply = self.notes_api("Resources/GetByFileId?" + self.encode("fileId=" + fid))
        # notes_api checks the outer status. The decrypted code can be a school code.
        values = reply.get("resourceList")
        if not isinstance(values, list) or any(not isinstance(row, dict) for row in values):
            raise CloudError("Invalid cloud-note resource list")
        if any(str(row.get("fileId")) != fid or str(row.get("userId")) != self.uid for row in values):
            raise CloudError("Cloud-note resources do not match the requested note and account")
        return values

    def storage(self, fid):
        ts = time.time_ns() // 1_000_000
        sign = hashlib.md5(f"{self.uid}+note_v2+res+2++0+{fid}+{ts}".encode()).hexdigest().upper()
        reply = self.call("/api/services/app/ObjectStorage/GenerateTokenV2Async",
                          dict(fc=1, fr=1, ft=2, fe="", fo="0", nonce=fid, ts=ts, sign=sign), retry_401=True)
        sts = reply.get("result") or {}
        if not all(sts.get(k) for k in ("bucket", "accessKeyId", "accessKeySecret", "securityToken")):
            raise CloudError("Cloud storage did not provide temporary credentials")
        bucket = sts["bucket"]
        endpoint = sts.get("endpoint") or f"{bucket}.{sts.get('region') or 'oss-cn-hangzhou'}.aliyuncs.com"
        u = urlsplit(oss_url(endpoint if "://" in endpoint else "https://" + endpoint))
        if not u.hostname.startswith(bucket + ".") or u.path not in ("", "/") or u.query:
            raise CloudError("Unexpected storage endpoint")
        return Storage("https://" + u.hostname, sts)


class Storage:
    def __init__(self, origin, sts):
        self.origin, self.sts = origin, sts

    def put(self, key, blob, mime):
        stamp = formatdate(usegmt=True)
        token, bucket = self.sts["securityToken"], self.sts["bucket"]
        canonical = f"PUT\n\n{mime}\n{stamp}\nx-oss-security-token:{token}\n/{bucket}/{key}"
        signed = hmac.new(self.sts["accessKeySecret"].encode(), canonical.encode(), hashlib.sha1)
        sig = base64.b64encode(signed.digest()).decode()
        request(self.origin + "/" + key, "PUT", blob, {
            "Date": stamp, "Content-Type": mime, "x-oss-security-token": token,
            "Authorization": f"OSS {self.sts['accessKeyId']}:{sig}",
        })
