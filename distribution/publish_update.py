"""Sign a tested native installer with an administrator-owned offline key."""
import argparse,base64,getpass,os,shutil
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from updates import canonical,verify_manifest,digest,atomic_json,version_tuple


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='cmd',required=True)
    key=sub.add_parser('keygen');key.add_argument('private',type=Path);key.add_argument('public',type=Path)
    publish=sub.add_parser('publish');publish.add_argument('--private',type=Path,required=True);publish.add_argument('--version',required=True);publish.add_argument('--platform',choices=['mac-arm64','mac-x86_64','windows-x64'],required=True);publish.add_argument('--file',type=Path,required=True);publish.add_argument('--folder',type=Path,required=True)
    a=parser.parse_args()
    if a.cmd=='keygen':
        password=getpass.getpass('Senha forte para proteger a chave privada: ')
        if len(password)<12 or password!=getpass.getpass('Repita: '):raise SystemExit('Senhas diferentes ou curtas.')
        k=Ed25519PrivateKey.generate();a.private.parent.mkdir(parents=True,exist_ok=True)
        fd=os.open(a.private,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,'wb') as f:f.write(k.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.BestAvailableEncryption(password.encode())))
        with a.public.open('xb') as f:f.write(k.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
        print('Chaves geradas. NUNCA publique a privada no Drive.');return
    version_tuple(a.version)
    k=serialization.load_pem_private_key(a.private.read_bytes(),password=getpass.getpass('Senha da chave privada: ').encode())
    if not isinstance(k,Ed25519PrivateKey):raise SystemExit('Chave incompatível.')
    release={'schema':1,'version':a.version,'platform':a.platform,'file':a.file.name,'size':a.file.stat().st_size,'sha256':digest(a.file)}
    envelope={'release':release,'signature':base64.b64encode(k.sign(canonical(release))).decode('ascii')}
    public=base64.b64encode(k.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)).decode('ascii')
    verify_manifest(envelope,public,a.platform)
    if not a.folder.is_dir():raise SystemExit('Pasta de publicação inexistente.')
    target=a.folder/a.file.name
    if target.exists() and digest(target)!=release['sha256']:raise SystemExit('Versão existente com conteúdo divergente. Não sobrescrever.')
    if not target.exists():
        tmp=target.with_name('.'+target.name+'.partial')
        with a.file.open('rb') as src,tmp.open('xb') as out:shutil.copyfileobj(src,out)
        if digest(tmp)!=release['sha256']:raise SystemExit('Falha de integridade da cópia.')
        os.replace(tmp,target)
    atomic_json(a.folder/f'release-{a.platform}.json',envelope)
    print('Instalador e manifesto assinado publicados na pasta selecionada.')

if __name__=='__main__':main()
