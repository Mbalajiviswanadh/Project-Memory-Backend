"""Minimal, self-contained HTML authorize page for OAuth 2.1 login/signup."""
from __future__ import annotations

import html


def render_authorize_page(
    *,
    client_name: str,
    redirect_host: str,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    code_challenge_method: str,
    scope: str,
    resource: str,
    mode: str = "login",
    email: str = "",
    error: str | None = None,
) -> str:
    esc = lambda s: html.escape(s or "", quote=True)
    is_register = mode == "register"
    err_html = f'<div class="error">{esc(error)}</div>' if error else ""

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Connect {esc(client_name)} · ProjectMemory</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Instrument+Serif&family=Manrope:wght@400;500;600&display=swap" rel="stylesheet" />
  <style>
    :root {{
      color-scheme: light dark;
      --bg: #F5F6F8; --surface: #FFFFFF; --surface-alt: #ECEEF2; --border: #E1E4EA;
      --text: #13161D; --muted: #667085; --accent: #4256D0; --accent-soft: #E6E9FB;
      --danger: #CC3D3D; --danger-bg: rgba(204,61,61,0.08);
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #0D0F14; --surface: #141720; --surface-alt: #1C2030; --border: #252A3A;
        --text: #E9EBF2; --muted: #8B92A8; --accent: #8795FF; --accent-soft: #1E2447;
        --danger: #F06A6A; --danger-bg: rgba(240,106,106,0.12);
      }}
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center;
      padding: 24px; background: var(--bg); color: var(--text);
      font-family: 'Manrope', ui-sans-serif, system-ui, sans-serif; -webkit-font-smoothing: antialiased;
    }}
    .card {{
      width: 100%; max-width: 410px; background: var(--surface); border: 1px solid var(--border);
      border-radius: 20px; padding: 32px 28px; box-shadow: 0 20px 50px -24px rgba(0,0,0,0.22);
    }}
    .brand {{ font-family: 'Instrument Serif', Georgia, serif; font-size: 32px; letter-spacing: -0.02em; margin: 0; }}
    .subtitle {{ margin: 8px 0 0; font-size: 14px; color: var(--muted); line-height: 1.5; }}
    .client-pill {{
      margin-top: 18px; padding: 12px 14px; border-radius: 12px; background: var(--surface-alt);
      border: 1px solid var(--border); display: flex; align-items: center; justify-content: space-between; gap: 12px;
      font-size: 13px;
    }}
    .client-name {{ font-weight: 600; color: var(--text); }}
    .client-host {{ font-size: 12px; color: var(--muted); }}
    .scope-tag {{
      font-size: 11px; font-weight: 600; padding: 4px 8px; border-radius: 999px;
      background: var(--accent-soft); color: var(--accent); white-space: nowrap;
    }}
    .tabs {{
      display: grid; grid-template-columns: 1fr 1fr; gap: 4px; margin-top: 20px;
      padding: 4px; background: var(--surface-alt); border-radius: 10px;
    }}
    .tab {{
      border: 0; background: transparent; color: var(--muted); padding: 8px 10px; border-radius: 7px;
      font: inherit; font-size: 13px; font-weight: 600; cursor: pointer; transition: 0.15s;
    }}
    .tab.active {{ background: var(--surface); color: var(--text); box-shadow: 0 1px 3px rgba(0,0,0,0.08); }}
    form {{ margin-top: 18px; display: flex; flex-direction: column; gap: 12px; }}
    label {{ display: block; font-size: 12px; font-weight: 600; color: var(--muted); margin-bottom: 6px; }}
    .field {{ position: relative; }}
    input[type="email"], input[type="password"], input[type="text"] {{
      width: 100%; border: 1px solid var(--border); background: var(--surface); color: var(--text);
      border-radius: 10px; padding: 10px 40px 10px 13px; font: inherit; font-size: 14px; outline: none;
      transition: border-color 0.15s;
    }}
    input:focus {{ border-color: var(--accent); }}
    .eye {{
      position: absolute; right: 10px; top: 50%; transform: translateY(-50%);
      border: 0; background: transparent; color: var(--muted); cursor: pointer; padding: 4px; display: flex;
    }}
    .eye:hover {{ color: var(--text); }}
    .error {{
      font-size: 13px; color: var(--danger); background: var(--danger-bg);
      padding: 10px 12px; border-radius: 10px; line-height: 1.4;
    }}
    .submit {{
      margin-top: 4px; width: 100%; border: 0; border-radius: 10px; padding: 11px 16px;
      background: var(--accent); color: #fff; font: inherit; font-size: 14px; font-weight: 600;
      cursor: pointer; transition: opacity 0.15s;
    }}
    .submit:hover {{ opacity: 0.92; }}
    .hidden {{ display: none; }}
    .foot {{ margin-top: 16px; font-size: 12px; color: var(--muted); text-align: center; line-height: 1.5; }}
  </style>
</head>
<body>
  <main class="card">
    <h1 class="brand">ProjectMemory</h1>
    <p class="subtitle">Sign in to connect your shared memory layer.</p>

    <div class="client-pill">
      <div>
        <div class="client-name">{esc(client_name)}</div>
        <div class="client-host">{esc(redirect_host or 'Authorized client')}</div>
      </div>
      <span class="scope-tag">Read &amp; Save Memory</span>
    </div>

    <div class="tabs" role="tablist">
      <button type="button" id="tab-login" class="tab {'active' if not is_register else ''}" onclick="setMode('login')">Sign in</button>
      <button type="button" id="tab-register" class="tab {'active' if is_register else ''}" onclick="setMode('register')">Create account</button>
    </div>

    <form method="post" action="/oauth/authorize">
      <input type="hidden" name="mode" id="mode-input" value="{esc(mode)}" />
      <input type="hidden" name="client_id" value="{esc(client_id)}" />
      <input type="hidden" name="redirect_uri" value="{esc(redirect_uri)}" />
      <input type="hidden" name="state" value="{esc(state)}" />
      <input type="hidden" name="code_challenge" value="{esc(code_challenge)}" />
      <input type="hidden" name="code_challenge_method" value="{esc(code_challenge_method)}" />
      <input type="hidden" name="scope" value="{esc(scope)}" />
      <input type="hidden" name="resource" value="{esc(resource)}" />

      <div>
        <label for="email">Email</label>
        <input id="email" name="email" type="email" required autocomplete="email" placeholder="you@example.com" value="{esc(email)}" />
      </div>

      <div>
        <label for="password">Password</label>
        <div class="field">
          <input id="password" name="password" type="password" required minlength="8" autocomplete="current-password" placeholder="8+ characters" />
          <button type="button" class="eye" aria-label="Show password" onclick="toggleVis('password', this)">
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"/><circle cx="12" cy="12" r="3"/></svg>
          </button>
        </div>
      </div>

      <div id="confirm-wrap" class="{'hidden' if not is_register else ''}">
        <label for="confirm_password">Confirm password</label>
        <div class="field">
          <input id="confirm_password" name="confirm_password" type="password" {'required' if is_register else ''} minlength="8" autocomplete="new-password" placeholder="Re-enter password" />
          <button type="button" class="eye" aria-label="Show confirm password" onclick="toggleVis('confirm_password', this)">
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"/><circle cx="12" cy="12" r="3"/></svg>
          </button>
        </div>
      </div>

      {err_html}

      <button type="submit" class="submit" id="submit-btn">
        {'Create account &amp; Authorize' if is_register else 'Sign in &amp; Authorize'}
      </button>
    </form>

    <p class="foot">You can disconnect {esc(client_name)} anytime from your ProjectMemory dashboard.</p>
  </main>

  <script>
    function setMode(mode) {{
      const isReg = mode === 'register';
      document.getElementById('mode-input').value = mode;
      document.getElementById('tab-login').classList.toggle('active', !isReg);
      document.getElementById('tab-register').classList.toggle('active', isReg);
      document.getElementById('confirm-wrap').classList.toggle('hidden', !isReg);
      const confirmInput = document.getElementById('confirm_password');
      confirmInput.required = isReg;
      document.getElementById('password').autocomplete = isReg ? 'new-password' : 'current-password';
      document.getElementById('submit-btn').textContent = isReg ? 'Create account & Authorize' : 'Sign in & Authorize';
    }}
    function toggleVis(id, btn) {{
      const input = document.getElementById(id);
      const show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      btn.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
    }}
  </script>
</body>
</html>"""
