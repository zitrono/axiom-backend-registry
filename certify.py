#!/usr/bin/env python3
"""certify.py: the certification run and the reader of the registry.

  certify.py run --repo REPO [--url URL] --commit COMMIT --folder DIR --release RELEASE_DIR [--write]
      The certification run (the backend's image is the digest in DIR/image.pin; an entry records it beside the release's image). Clones REPO (a URL or a path; URL, if given, is the name printed for it), checks out COMMIT in a clean directory, and runs the backend's own ./check (the four checks of the
      backend's folder DIR) in the backend's own image, which ./check has compared by layers with the release's. Prints the entry: everything the run knows and nothing authored,
      then the two authored lines as the entry begins them (hardware evidence: none unless --hardware TEXT; the last line, the owner-approval line below). With --write the entry is also written to entries/<backend>-<commit9>-<release9>.txt; a file that exists is never overwritten.
      Refuses (exit 2) a backend whose framework.pin is not the digest of RELEASE_DIR's manifest.json, and exits 1 when ./check is red
      (nothing is written then).
  certify.py status --folder DIR
      Reads the trusted-base file of the checkout in DIR (the file the entries name) and says whether an entry holds the owner's approval of
      exactly that file's sha256: `approved` and the entry, or `UNAPPROVED`. A changed file has another sha256, so it shows as unapproved.
  certify.py test
      The hermetic tests of the reader and of the entry's form.

An entry is a text file, never edited: a new pair is a new entry, and a withdrawal is a line added at its end (`withdrawn: DATE; WORDS`). The
owner's approval is a line added after the entry, never an edit of its last line (the line that says the approval is the line below):
  approved: sha256:<64 hex> by owner on <date>[; "<the owner's words>"]
the hex being the trusted-base sha256 the entry prints.
"""
import argparse, hashlib, json, os, pathlib, re, shutil, subprocess, sys, tempfile, time

HERE = pathlib.Path(__file__).resolve().parent
ENTRIES = HERE / 'entries'
TRUSTED_BASE = 'lib/TrustedBase.v'      # the trusted-base file of a backend folder, as the layout of section 4 names it
RESULTS = 'lib'                         # under _build/default/ of the folder: where the checks print


def sha256_bytes(b): return hashlib.sha256(b).hexdigest()


def git(*args, cwd=None):
    return subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def indent(text): return ''.join('    ' + l + '\n' if l.strip() else '\n' for l in text.rstrip('\n').split('\n'))


def build_entry(info):
    """the printed part of an entry, from a dict of what the run found"""
    L = []
    L.append('entry: %s %s at %s against framework release %s' % (info['backend'], info['folder'], info['commit'][:9], info['release_commit'][:9]))
    L.append('')
    L.append('backend repository: %s' % info['repo'])
    L.append('backend folder: %s' % info['folder'])
    L.append('backend commit: %s' % info['commit'])
    L.append('backend tag: %s' % (info['tags'] or 'none'))
    L.append('')
    L.append('framework release commit: %s' % info['release_commit'])
    L.append('framework release image: %s' % info['image'])
    L.append('framework release manifest sha256: %s' % info['pin'])
    L.append('backend image: %s' % info['backend_image'])
    L.append('')
    L.append('certification run: the backend\'s own ./check from a clean checkout of the commit, in the backend\'s image (the release\'s image with layers added, compared by docker\'s layer list before the build); exit status %d, %d s' % (info['status'], info['seconds']))
    L.append('build: %s' % info['build'])
    L.append('rocqchk: %s' % info['rocqchk'])
    L.append('assumptions: the print of the instance side %s the print of the trusted base\'s axioms; the scope sentence %s' % (info['assump_eq'], info['scope_eq']))
    L.append('acceptance: the print over the released applications %s' % info['accept_eq'])
    L.append('')
    L.append('printed assumptions of the instance side (assumptions_backend.out):')
    L.append(indent(info['assumptions']).rstrip('\n'))
    L.append('printed assumptions of the trusted base\'s axioms (allowance_backend.out):')
    L.append(indent(info['allowance']).rstrip('\n'))
    L.append('acceptance print (app_accept.out):')
    L.append(indent(info['accept']).rstrip('\n'))
    L.append('')
    L.append('trusted-base file: %s/%s' % (info['folder'], TRUSTED_BASE))
    L.append('trusted-base sha256: %s' % info['tb_sha'])
    L.append('trusted-base list (the file, verbatim):')
    L.append(indent(info['tb_text']).rstrip('\n'))
    L.append('')
    L.append('hardware evidence: %s' % info['hardware'])
    L.append('owner approval: the line below, added by the owner (`approved: sha256:<hex> by owner on <date>`); none means not approved')
    return '\n'.join(L) + '\n'


def run(a):
    rel = pathlib.Path(a.release).resolve()
    manifest = json.loads((rel / 'manifest.json').read_text())
    pin = 'sha256:' + sha256_bytes((rel / 'manifest.json').read_bytes())
    scratch = pathlib.Path(tempfile.mkdtemp(prefix='certify.', dir=os.environ.get('CERTIFY_SCRATCH')))
    try:
        co = scratch / 'checkout'
        subprocess.run(['git', 'clone', '-q', a.repo, str(co)], check=True)
        commit = git('rev-parse', a.commit + '^{commit}', cwd=co)
        subprocess.run(['git', 'checkout', '-q', '--detach', commit], cwd=co, check=True)
        tags = ' '.join(git('tag', '--points-at', commit, cwd=co).split())
        folder = co / a.folder
        have = (folder / 'framework.pin').read_text().strip()
        if have != pin:
            print('refused: %s/framework.pin is %s, the release %s has the manifest digest %s: not a pair' % (a.folder, have, rel.name, pin), file=sys.stderr); return 2
        img = folder / 'image.pin'
        if not img.is_file(): print('refused: %s/image.pin is missing: a backend names its image by digest' % a.folder, file=sys.stderr); return 2
        backend_image = img.read_text().strip()
        t = time.time()
        p = subprocess.run([str(folder / 'check')], cwd=folder, capture_output=True, text=True, env=dict(os.environ, FRAMEWORK_RELEASES=str(rel.parent)))
        seconds = round(time.time() - t)
        if p.returncode:
            print('the checks are red (exit %d); nothing is printed as an entry:\n%s%s' % (p.returncode, p.stdout[-1500:], p.stderr[-1500:]), file=sys.stderr); return 1
        out = folder / '_build/default' / RESULTS
        rd = lambda n: (out / n).read_text()
        rq = rd('rocqchk.out'); last = 'Modules were successfully checked'
        if last not in rq.splitlines(): print('the rocqchk report does not say "%s"' % last, file=sys.stderr); return 1
        tb = (folder / TRUSTED_BASE).read_bytes()
        url = a.url or a.repo
        repo_name = url.rstrip('/').removesuffix('.git').split('/')[-1]
        info = dict(backend=repo_name, folder=a.folder, repo=url, commit=commit, tags=tags, release_commit=manifest['commit'], image=manifest['image'], backend_image=backend_image, pin=pin,
                    status=p.returncode, seconds=seconds,
                    build='green (dune build @verify built the theory: %d .vo files)' % len(list(out.glob('*.vo'))),
                    rocqchk='green (rocqchk over each module of the library: "%s")' % last,
                    assump_eq='equals' if rd('assumptions_backend.out') == rd('allowance_backend.out') else 'DIFFERS FROM', scope_eq='equals expected-scope.txt' if rd('scope_backend.out') == (folder / 'expected-scope.txt').read_text() else 'DIFFERS FROM expected-scope.txt',
                    accept_eq='equals expected-accept.txt' if rd('app_accept.out') == (folder / 'expected-accept.txt').read_text() else 'DIFFERS FROM expected-accept.txt',
                    assumptions=rd('assumptions_backend.out'), allowance=rd('allowance_backend.out'), accept=rd('app_accept.out'),
                    tb_sha='sha256:' + sha256_bytes(tb), tb_text=tb.decode(), hardware=a.hardware)
        entry = build_entry(info)
        print(entry, end='')
        if a.write:
            ENTRIES.mkdir(exist_ok=True)
            dest = ENTRIES / ('%s-%s-%s-%s.txt' % (repo_name, a.folder.strip('/').replace('/', '-'), commit[:9], manifest['commit'][:9]))
            if dest.exists(): print('refused: %s exists; an entry is never edited' % dest, file=sys.stderr); return 2
            dest.write_text(entry); print('written: %s' % dest, file=sys.stderr)
        return 0
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


APPROVAL = re.compile(r'^approved: (sha256:[0-9a-f]{64}) by owner on (\d{4}-\d{2}-\d{2})(?:; ".+")?$', re.M)
WITHDRAWN = re.compile(r'^withdrawn: ', re.M)


def status_of(sha, entries_dir):
    """the entry that holds the owner's approval of exactly SHA and is not withdrawn: its name, else None; a list of entries that name SHA unapproved"""
    approved, pending = None, []
    for f in sorted(pathlib.Path(entries_dir).glob('*.txt')):
        t = f.read_text()
        if 'trusted-base sha256: %s' % sha not in t: continue
        m = [x for x in APPROVAL.findall(t) if x[0] == sha]
        if m and not WITHDRAWN.search(t): approved = approved or f.name
        else: pending.append(f.name)
    return approved, pending


def status(a):
    tb = pathlib.Path(a.folder) / TRUSTED_BASE
    sha = 'sha256:' + sha256_bytes(tb.read_bytes())
    ok, pend = status_of(sha, ENTRIES)
    if ok: print('approved: %s of %s, entry %s' % (tb, sha, ok)); return 0
    print('UNAPPROVED: %s has %s; %s' % (tb, sha, ('entries naming it without the owner\'s approval (or withdrawn): ' + ', '.join(pend)) if pend else 'no entry names it')); return 1


def test():
    import unittest
    class T(unittest.TestCase):
        def setUp(self): self.d = pathlib.Path(tempfile.mkdtemp())
        def tearDown(self): shutil.rmtree(self.d)
        def entry(self, name, sha, tail):
            (self.d / name).write_text('trusted-base sha256: %s\n%s\n' % (sha, tail))
        def test_pending_is_unapproved(self):
            s = 'sha256:' + 'a' * 64; self.entry('e1.txt', s, 'owner approval: pending')
            self.assertEqual(status_of(s, self.d), (None, ['e1.txt']))
        def test_approved_names_the_sha(self):
            s = 'sha256:' + 'a' * 64; self.entry('e1.txt', s, 'approved: %s by owner on 2026-12-09; "approved"' % s)
            self.assertEqual(status_of(s, self.d), ('e1.txt', []))
        def test_changed_file_is_unapproved(self):
            s = 'sha256:' + 'a' * 64; self.entry('e1.txt', s, 'approved: %s by owner on 2026-12-09; "approved"' % s)
            self.assertEqual(status_of('sha256:' + 'b' * 64, self.d), (None, []))
        def test_withdrawn_is_not_approved(self):
            s = 'sha256:' + 'a' * 64; self.entry('e1.txt', s, 'approved: %s by owner on 2026-12-09\nwithdrawn: 2026-12-10; "x"' % s)
            self.assertEqual(status_of(s, self.d), (None, ['e1.txt']))
        def test_approval_of_another_file_does_not_count(self):
            s = 'sha256:' + 'a' * 64; o = 'sha256:' + 'b' * 64; self.entry('e1.txt', s, 'approved: %s by owner on 2026-12-09' % o)
            self.assertEqual(status_of(s, self.d), (None, ['e1.txt']))
        def test_entry_records_both_images(self):
            keys = 'backend folder repo commit tags release_commit pin build rocqchk assump_eq scope_eq accept_eq assumptions allowance accept tb_sha tb_text hardware'.split()
            info = {k: 'x' for k in keys}; info.update(commit='c' * 40, release_commit='r' * 40, status=0, seconds=1, image='sha256:' + '1' * 64, backend_image='sha256:' + '2' * 64)
            e = build_entry(info)
            self.assertIn('framework release image: sha256:' + '1' * 64, e); self.assertIn('backend image: sha256:' + '2' * 64, e)
            self.assertTrue(e.splitlines()[-1].startswith('owner approval: the line below')); self.assertNotIn('pending', e)
            self.entry('e2.txt', 'sha256:' + 'a' * 64, e.splitlines()[-1]); self.assertEqual(status_of('sha256:' + 'a' * 64, self.d), (None, ['e2.txt']))      # the printed line is no approval
    r = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(T))
    return 0 if r.wasSuccessful() else 1


def main(argv):
    ap = argparse.ArgumentParser(prog='certify'); sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('run'); r.add_argument('--repo', required=True); r.add_argument('--url'); r.add_argument('--commit', required=True); r.add_argument('--folder', required=True); r.add_argument('--release', required=True); r.add_argument('--hardware', default='none'); r.add_argument('--write', action='store_true')
    s = sub.add_parser('status'); s.add_argument('--folder', required=True)
    sub.add_parser('test')
    a = ap.parse_args(argv)
    return {'run': run, 'status': status, 'test': lambda _: test()}[a.cmd](a)


if __name__ == '__main__': sys.exit(main(sys.argv[1:]))
