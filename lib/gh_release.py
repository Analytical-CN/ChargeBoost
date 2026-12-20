#!/usr/bin/env python3
"""发布授权 / 草稿 Release / 资产上传校验 / 发布 的 GitHub 实现。

由 scripts/*.sh 行为脚本以动作名调用；stdout 仅结果 JSON，日志写 stderr。
退出码：10 授权/校验失败，30 远端或网络错误，50 内部错误。
"""
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

PROJECT = Path(os.environ.get("FRAMEWORK_PROJECT", ".")).resolve()
DIST = PROJECT / "dist"
STATE = PROJECT / ".framework" / "release-draft.json"
API = "https://api.github.com"


class Err(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


def log(msg):
    print(msg, file=sys.stderr)


def get_token():
    for name in ("GH_TOKEN", "GITHUB_TOKEN"):
        v = os.environ.get(name, "").strip()
        if v:
            return v
    path = os.environ.get("CB_GH_TOKEN_FILE", "").strip()
    if path:
        p = Path(path).expanduser()
        if not p.is_file():
            raise Err(10, f"CB_GH_TOKEN_FILE 不存在: {p}")
        tok = p.read_text(encoding="utf-8").strip()
        if not tok:
            raise Err(10, f"token 文件为空: {p}")
        return tok
    raise Err(10, "未配置 GitHub 凭据：导出 GH_TOKEN，或在 config/chain.local.conf 设置 CB_GH_TOKEN_FILE")


def repo():
    return os.environ.get("CB_REPO", "Analytical-CN/ChargeBoost").strip()


def req_headers(token, content_type=None, accept="application/vnd.github+json"):
    h = {
        "Accept": accept,
        "Authorization": f"Bearer {token}",
        "User-Agent": "charge-boost-chain",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if content_type:
        h["Content-Type"] = content_type
    return h


def http(method, url, token, *, data=None, raw=None, allow=()):
    """返回 (status, payload)。非 2xx 且不在 allow 时抛 Err(10/30)。"""
    body, ct = None, None
    if data is not None:
        body, ct = json.dumps(data).encode("utf-8"), "application/json"
    elif raw is not None:
        body, ct = raw, "application/octet-stream"
    req = urllib.request.Request(url, data=body, method=method,
                                 headers=req_headers(token, ct))
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            status, payload = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, payload = e.code, e.read()
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise Err(30, f"网络错误 {method} {url}: {e}")
    if not (200 <= status < 300) and status not in allow:
        detail = payload[:300].decode("utf-8", "replace")
        code = 10 if 400 <= status < 500 and status not in (408, 429) else 30
        raise Err(code, f"{method} {url} HTTP {status}: {detail}")
    return status, payload


def jload(payload, what):
    try:
        return json.loads(payload.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise Err(30, f"{what} 返回非 JSON: {e}")


def read_json(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as e:
        raise Err(50, f"读取 {p} 失败: {e}")


def write_json(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".tmp.{os.getpid()}")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def gh(path):
    return f"{API}/repos/{repo()}{path}"


def action_token():
    print(get_token())


def action_authorize():
    tok = get_token()
    st, payload = http("GET", gh(""), tok)
    data = jload(payload, "GET repo")
    perms = data.get("permissions") or {}
    if perms.get("push") is not True:
        raise Err(10, f"token 对 {repo()} 无 push 权限（permissions={perms}）")
    log(f"[authorize] ok: {data.get('full_name')} push=true")
    print(json.dumps({"authorized": True, "repo": data.get("full_name")}, ensure_ascii=False))


def action_upsert():
    tok = get_token()
    version = os.environ.get("FRAMEWORK_VERSION", "").strip()
    if not version:
        raise Err(10, "缺少 FRAMEWORK_VERSION")
    tag = f"v{version}"
    body_p = DIST / "release-notes.md"
    if not body_p.is_file():
        raise Err(10, f"缺少 {body_p}（先运行 dev 链 package）")
    body = body_p.read_text(encoding="utf-8")
    manifest = read_json(DIST / "manifest.json", None)
    if not isinstance(manifest, dict) or manifest.get("releaseVersion") != version:
        raise Err(10, "dist/manifest.json 缺失或 releaseVersion 与 FRAMEWORK_VERSION 不一致")
    p = subprocess.run(["git", "-C", str(PROJECT), "rev-parse", "HEAD"],
                       capture_output=True, text=True)
    if p.returncode != 0 or not p.stdout.strip():
        raise Err(10, f"无法读取 HEAD commit: {p.stderr.strip()}")
    target = p.stdout.strip()
    prefix = os.environ.get("CB_RELEASE_NAME_PREFIX", "Charge Boost").strip()
    name = f"{prefix} {tag}".strip()

    qtag = urllib.parse.quote(tag, safe="")
    # 草稿 release 无法按 tag 查询（/releases/tags 只返回已发布），先列最近 release 找草稿
    rel = None
    _, pl = http("GET", gh("/releases?per_page=100"), tok)
    for r in jload(pl, "list releases"):
        if r.get("tag_name") == tag and r.get("draft"):
            rel = r
            break
    if rel is None:
        st, payload = http("GET", gh(f"/releases/tags/{qtag}"), tok, allow=(404,))
        if st != 404:
            rel = jload(payload, "get release by tag")
    if rel is None:
        st, payload = http("POST", gh("/releases"), tok, data={
            "tag_name": tag, "target_commitish": target, "name": name,
            "body": body, "draft": True, "prerelease": False,
        })
        rel = jload(payload, "create release")
        log(f"[upsert] created draft release id={rel['id']} tag={tag}")
    elif rel.get("draft"):
        st, payload = http("PATCH", gh(f"/releases/{rel['id']}"), tok, data={
            "name": name, "body": body, "target_commitish": target, "draft": True,
        })
        rel = jload(payload, "update draft release")
        log(f"[upsert] updated draft release id={rel['id']} tag={tag}")
    else:
        log(f"[upsert] release already published id={rel['id']} tag={tag}（幂等继续）")

    prev = read_json(STATE, {}) if isinstance(read_json(STATE, {}), dict) else {}
    uploaded = prev.get("uploaded", []) if prev.get("release_id") == rel["id"] else []
    write_json(STATE, {
        "release_id": rel["id"], "tag": tag, "upload_url": rel["upload_url"],
        "html_url": rel.get("html_url"), "draft": bool(rel.get("draft")),
        "uploaded": uploaded,
    })
    print(json.dumps({"release_id": rel["id"], "tag": tag, "draft": bool(rel.get("draft"))},
                     ensure_ascii=False))


def _assets_names(manifest):
    return [a["name"] for a in manifest.get("assets", [])]


def action_upload():
    tok = get_token()
    s = read_json(STATE, None)
    if not isinstance(s, dict) or not s.get("release_id"):
        raise Err(10, "缺少 .framework/release-draft.json（先运行 release-upsert）")
    rid = s["release_id"]
    manifest = read_json(DIST / "manifest.json", None)
    if not isinstance(manifest, dict):
        raise Err(10, "缺少 dist/manifest.json")
    upload = (s.get("upload_url") or "").split("{", 1)[0]
    if not upload:
        raise Err(30, "release-draft.json 缺少 upload_url")
    _, pl = http("GET", gh(f"/releases/{rid}/assets?per_page=100"), tok)
    existing = {a["name"]: a["id"] for a in jload(pl, "list assets")}
    uploaded = [u for u in s.get("uploaded", []) if u.get("name") in existing]
    for asset in manifest["assets"]:
        name = asset["name"]
        fp = DIST / name
        if not fp.is_file():
            raise Err(10, f"缺少产物 {fp}")
        if name in existing:
            http("DELETE", gh(f"/releases/assets/{existing[name]}"), tok, allow=(404,))
            log(f"[upload] deleted old asset {name}")
        url = f"{upload}?name={urllib.parse.quote(name, safe='')}"
        _, pl = http("POST", url, tok, raw=fp.read_bytes())
        a = jload(pl, f"upload {name}")
        uploaded = [u for u in uploaded if u.get("name") != name]
        uploaded.append({"id": a["id"], "name": a.get("name", name)})
        s["uploaded"] = uploaded
        write_json(STATE, s)
        log(f"[upload] {name} -> id={a['id']} size={a.get('size')}")
    print(json.dumps({"uploaded": len(manifest["assets"])}, ensure_ascii=False))


def action_verify_assets():
    tok = get_token()
    s = read_json(STATE, None)
    if not isinstance(s, dict) or not s.get("release_id"):
        raise Err(10, "缺少 release-draft.json")
    rid = s["release_id"]
    manifest = read_json(DIST / "manifest.json", None)
    if not isinstance(manifest, dict):
        raise Err(10, "缺少 dist/manifest.json")
    _, pl = http("GET", gh(f"/releases/{rid}/assets?per_page=100"), tok)
    remote = {a["name"]: a for a in jload(pl, "list assets")}
    expected = _assets_names(manifest)
    missing = [n for n in expected if n not in remote]
    extra = [n for n in remote if n not in expected]
    if missing or extra:
        raise Err(30, f"远端资产不一致 missing={missing} extra={extra}")
    for a in manifest["assets"]:
        name = a["name"]
        asset = remote[name]
        out = None
        try:
            out = _download(tok, asset["url"])
        except Err:
            raise
        import hashlib
        digest = hashlib.sha256(out).hexdigest()
        if digest != a["sha256"] or len(out) != a["size"]:
            raise Err(30, f"资产校验不一致 {name}: remote={digest}/{len(out)} "
                           f"expected={a['sha256']}/{a['size']}")
        log(f"[verify-assets] ok {name} sha256={digest[:12]}… size={len(out)}")
    write_json(DIST / "assets-verified.json", {"release_id": rid, "tag": s.get("tag"),
                                               "assets": {a["name"]: a["sha256"] for a in manifest["assets"]}})
    print(json.dumps({"verified": True, "assets": len(expected)}, ensure_ascii=False))


def _download(token, url):
    """下载 asset（API 302 到对象存储；跨主机时移除 Authorization）。"""
    class NoAuthRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            new = super().redirect_request(req, fp, code, msg, headers, newurl)
            if new is not None:
                old_host = urllib.parse.urlparse(req.full_url).netloc
                new_host = urllib.parse.urlparse(newurl).netloc
                if old_host != new_host:
                    new.remove_header("Authorization")
            return new

    opener = urllib.request.build_opener(NoAuthRedirect)
    req = urllib.request.Request(url, headers=req_headers(token, accept="application/octet-stream"))
    try:
        with opener.open(req, timeout=60) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise Err(30, f"下载资产失败 HTTP {e.code}")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise Err(30, f"下载资产网络错误: {e}")


def action_publish():
    tok = get_token()
    s = read_json(STATE, None)
    if not isinstance(s, dict) or not s.get("release_id"):
        raise Err(10, "缺少 release-draft.json")
    rid = s["release_id"]
    _, pl = http("GET", gh(f"/releases/{rid}"), tok)
    rel = jload(pl, "get release")
    if not rel.get("draft"):
        log("[publish] already published（幂等）")
    else:
        try:
            _, pl = http("PATCH", gh(f"/releases/{rid}"), tok, data={"draft": False})
            rel = jload(pl, "publish release")
        except Err as e:
            # 超时/5xx 时复查是否已生效：publish 不可逆，一旦已发布就算成功
            log(f"[publish] PATCH 异常，复查状态: {e}")
            try:
                _, pl2 = http("GET", gh(f"/releases/{rid}"), tok)
                rel = jload(pl2, "get release after error")
            except Err:
                raise e
            if rel.get("draft"):
                raise e
    if rel.get("draft"):
        raise Err(30, "PATCH 后仍未发布（仍为 draft），保留草稿待重试")
    s["draft"] = False
    s["html_url"] = rel.get("html_url") or s.get("html_url")
    write_json(STATE, s)
    log(f"[publish] done {s.get('tag')} {s.get('html_url')}")
    print(json.dumps({"published": True, "url": s.get("html_url")}, ensure_ascii=False))


def action_rollback_upsert():
    tok = get_token()
    s = read_json(STATE, None)
    if not isinstance(s, dict) or not s.get("release_id"):
        log("[rollback-upsert] 无草稿状态，跳过")
        return
    if not s.get("draft"):
        log("[rollback-upsert] Release 已发布（不可逆），不删除")
        return
    rid = s["release_id"]
    http("DELETE", gh(f"/releases/{rid}"), tok, allow=(404,))
    try:
        STATE.unlink()
    except FileNotFoundError:
        pass
    log(f"[rollback-upsert] 删除草稿 release id={rid}")


def action_rollback_assets():
    tok = get_token()
    s = read_json(STATE, None)
    if not isinstance(s, dict) or not s.get("uploaded"):
        log("[rollback-assets] 无已上传资产，跳过")
        return
    for a in list(s.get("uploaded", [])):
        http("DELETE", gh(f"/releases/assets/{a['id']}"), tok, allow=(404,))
        log(f"[rollback-assets] 删除资产 {a.get('name')}")
    s["uploaded"] = []
    write_json(STATE, s)


ACTIONS = {
    "token": action_token,
    "authorize": action_authorize,
    "upsert": action_upsert,
    "upload": action_upload,
    "verify-assets": action_verify_assets,
    "publish": action_publish,
    "rollback-upsert": action_rollback_upsert,
    "rollback-assets": action_rollback_assets,
}


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ACTIONS:
        log("用法: gh_release.py <" + "|".join(ACTIONS) + ">")
        sys.exit(50)
    try:
        ACTIONS[sys.argv[1]]()
    except Err as e:
        log(f"error: {e}")
        sys.exit(e.code)


if __name__ == "__main__":
    main()
