import re, subprocess, shutil,sys
from pathlib import Path
from textwrap import indent
path = Path.home()/'.dsh/web-launch-token'
if path.exists():
    raise SystemExit('Check existing DSH token first')
effort=sys.argv[1]
if effort not in ('low','high','max','off','medium'):
    raise SystemExit('invalid effort')
overlay=Path(__file__).with_name('flash.yml')
folder=Path.home()/'.dsh/.agent-presets/liangshen'
plugins=(folder/'agent.cordis.yml').read_text(encoding='utf8')
plugins=re.sub(r'(?ms)^- id: delegation.*?(?=^- id: )','',plugins)
plugins=plugins.replace('name: ./','name: '+folder.as_uri()+'/').replace('    text: You are','    prefix: You are')
src=folder/'tool-bootstrap.mjs'
local=Path(__file__).with_name('tool-bootstrap.mjs')
js=src.read_text(encoding='utf8').replace('const events = session.events','const events = session.snapshotEvents()')
js=js.replace("'deployment:persona',", "'deployment:persona-prefix', 'deployment:persona',")
js=js.replace("state.turnEnded = true","if (event.data?.reason?.kind === 'completed') state.turnEnded = true")
js=js[:js.index('    const available = new Set(assembled.tools')] + js[js.index('    const sections = Array.isArray(assembled.sections)'):]
js=js.replace('tools: assembled.tools.filter(tool => bootstrap.has(tool.name)),','')
js=js.replace('    const decision = await next()',"""    const st = refresh(payload.agent, policy)
    if (st && !st.promoted && !st.releaseFilter) {
      st.releaseFilter = payload.agent.ctx.tools.restrict({allow:[...shellTools,...commonTools,...(st.hasCompacted?compactionTools:[])]})
    }
    const decision = await next()""")
js=js.replace('function applyPresentation(agent, state, policy) {','function applyPresentation(agent, state, policy) { state.releaseFilter?.(); state.releaseFilter = null')
if '--promoted' in sys.argv:
    plugins+="\n- id: tool-executor-ptc\n  name: '@deepseek-ai/dsh-tool-executor-ptc'\n"
    js=js.replace("tools.presentAs('code')","(() => {})")
local.write_text(js,encoding='utf8')
plugins=plugins.replace(src.as_uri(),local.as_uri())
overlay.write_text(f"""- id: agent-default-model
  name: '@deepseek-ai/dsh-agent-default-model'
  config:
    provider: deepseek-official
    model: deepseek-flash
    reasoningEffort: {effort}
- insert:
    - id: preset-liangshen
      name: '@deepseek-ai/dsh-agent-preset'
      config:
        id: liangshen
        name: 梁神模式
        order: 4
        plugins:
"""+indent(plugins,'          '),encoding='utf8')
p = subprocess.Popen([shutil.which('dsh.cmd'),'web','--patch',str(overlay),'--host','127.0.0.1','--port','13080','--no-open'],
                     stdout=subprocess.PIPE,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL)
m=None
for line in p.stdout:
    if b'token' not in line.lower() and re.search(rb'error|failed|invalid|cannot',line,re.I):
        print(line.decode(errors='replace')[:350],flush=True)
    m = re.search(rb'127\.0\.0\.1:13080/\?token=([\w.-]+)',line)
    if m:
        with path.open('xb') as f:
            f.write(m[1])
        subprocess.run(['pwsh.exe','-NoProfile','-Command',"""$file="$HOME/.dsh/web-launch-token"; $acl=Get-Acl $file; $me=[System.Security.Principal.WindowsIdentity]::GetCurrent().User; $acl.SetOwner($me); $acl.SetAccessRuleProtection($true,$false); $acl.SetAccessRule([System.Security.AccessControl.FileSystemAccessRule]::new($me,'FullControl','Allow')); Set-Acl -Path $file -AclObject $acl; """],check=True)
        break
for line in p.stdout:
    pass
p.wait()
if m and path.exists() and path.read_bytes()==m[1]:
    path.unlink()
