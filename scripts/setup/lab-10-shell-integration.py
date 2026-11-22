#!/usr/bin/env python3
"""Install the course environment hook in the active user's Zsh startup file."""
from pathlib import Path
import os
import shlex
root=Path(__file__).resolve().parents[2]
rc=Path.home()/'.zshrc'
start='# BEGIN USMS COURSE ENVIRONMENT'
end='# END USMS COURSE ENVIRONMENT'
old=rc.read_text() if rc.exists() else ''
backup=root/'outputs/lab-10-zshrc-before.txt'
if not backup.exists():
    backup.write_text(old); backup.chmod(0o600)
block=start+'\nsource '+shlex.quote(str(root/'configs/course.env'))+'\n'+end
if start in old:
    before,rest=old.split(start,1)
    _,after=rest.split(end,1)
    new=before+block+after
else:
    new=old+'\n'+block+'\n'
rc.write_text(new)
print('Installed course environment hook in',rc)
