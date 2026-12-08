# axiom-backend-registry

The registry of certified pairs of the axiom framework: one entry for each pair of a backend commit with a framework release, a text file under `entries/`.

## An entry

Printed by the certification run (`certify.py run`), which clones the backend's repository, checks out the commit in a clean directory and runs the backend's own `./check` (its four checks: build, rocqchk, the assumptions print against the trusted base, the acceptance print) in the backend's own image:

- the backend's repository, folder, commit and tag (or none);
- the framework release: commit, image digest, sha256 of its `manifest.json`;
- the backend's own image digest (`image.pin` of the backend's folder): the release's image with layers added, which the backend's `./check` compares by docker's layer list before it builds;
- the results of the build and of rocqchk, the assumptions check and the acceptance check;
- the printed assumptions;
- the sha256 of the trusted-base file, and the list itself (the file, verbatim).

Written by a person: `hardware evidence: ` (who tested, on what, when, where the record is; or `none`), and the owner's approval. The entry ends with the line ``owner approval: the line below, added by the owner (`approved: sha256:<hex> by owner on <date>`); none means not approved``, which stays true after the approval is added: no such line below it means not approved. The approval is a line added after the entry, never an edit of it: `approved: sha256:<hex> by owner on <date>`, optionally followed by `; "<the owner's words>"`, the hex being the trusted-base sha256 the entry prints. That line is what `certified` means; there is no status field.

An entry is never edited. A new pair is a new entry. A withdrawal is a line added at the end: `withdrawn: <date>; <words>`. `certify.py run --write` refuses to overwrite an entry.

## Commands

    ./certify.py run --repo REPO [--url URL] --commit COMMIT --folder DIR --release RELEASE_DIR [--hardware TEXT] [--write]
    ./certify.py status --folder DIR    # is the trusted-base file of the checkout in DIR approved by an entry, by its sha256?
    ./certify.py test

`run` refuses a backend whose `framework.pin` is not the manifest digest of the release (not a pair), and prints no entry when `./check` is red. `status` says `UNAPPROVED` for a trusted-base file whose sha256 no entry holds an approval of, so a changed file shows as unapproved.

Releases are read from a directory on this machine (`/mnt/nvme/gc-dev/releases/framework/<commit9>/`); the backend's `./check` finds the one its pin names.
