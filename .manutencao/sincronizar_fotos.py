"""Sincroniza somente as prévias públicas em um checkout exclusivo da estação do e-commerce."""
from pathlib import Path
import json,logging,os,subprocess,sys
from logging.handlers import RotatingFileHandler
from time import sleep
root=Path(__file__).resolve().parent
repo=root/'checkout-fotos'
settings=json.loads((root/'origem-fotos.json').read_text('utf-8-sig'))
handler=RotatingFileHandler(root/'sincronizacao-fotos.log',maxBytes=250000,backupCount=2,encoding='utf8')
logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s',handlers=[handler])
environment={**os.environ,'GIT_TERMINAL_PROMPT':'0','GCM_INTERACTIVE':'never','PYTHONIOENCODING':'utf-8'}
def run(args,check=True):
    result=subprocess.run(args,cwd=repo,env=environment,capture_output=True,text=True,encoding='utf8',errors='replace',creationflags=subprocess.CREATE_NO_WINDOW)
    if check and result.returncode:raise RuntimeError(result.stderr[-2400:] or result.stdout[-2400:] or str(result.returncode))
    return result
def git(*args,check=True):
    return run(['git','-c','credential.interactive=false',*args],check)
def sync():
    # This detached worktree belongs to the photo job. Reconcile only generated assets.
    if git('status','--porcelain','--untracked-files=no','--','.',':(exclude)fotos').stdout.strip():
        raise RuntimeError('Alterações fora de fotos no checkout da rotina.')
    git('fetch','--quiet','origin','main')
    git('rebase','--autostash','origin/main')
    output=run([sys.executable, str(root/'gerar_fotos.py'),str(repo),settings['origem'],str(root/'estado-fotos-sync.json')]).stdout
    logging.info(output[-2000:].strip())
    logging.info(run([sys.executable,str(root/'preparar_recortes.py'),str(repo),str(root/'estado-recortes-sync.json')]).stdout[-700:].strip())
    git('add','-A','--','fotos')
    changed=git('diff','--cached','--quiet',check=False).returncode
    if changed==1:git('commit','-m','Sincroniza fotos de produtos do e-commerce')
    elif changed!=0:raise RuntimeError('Falha ao verificar alterações das fotos.')
    if git('rev-list','--count','origin/main..HEAD').stdout.strip()=='0':return
    for attempt in range(3):
        result=git('push','origin','HEAD:main',check=False)
        if result.returncode==0:return
        if attempt==2:raise RuntimeError(result.stderr)
        git('fetch','origin','main')
        rebased=git('rebase','origin/main',check=False)
        if rebased.returncode:
            git('rebase','--abort')
            raise RuntimeError('Conflito de publicação das fotos.')
        sleep(2)
if __name__=='__main__':
    try:sync()
    except Exception:
        logging.exception('Não foi possível concluir. A próxima execução tentará novamente.')
        raise SystemExit(1)
