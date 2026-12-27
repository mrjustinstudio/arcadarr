# Publishing the public repo

The working repo stays private. Its history carries personal names in
the commits, so it is never made public and never pushed to the public
repo. The public repo starts from a fresh copy with one commit by the
public identity, **Mr. Justin Studio <hello@mrjustin.studio>**.

`scripts/make-public.sh` enforces this: it refuses to make a repo public
while any commit in it is by another identity.

## First publish

1. Commit everything that should go public in the private repo, and
   check that CI (or the local checks) pass.
2. Keep a private word list **outside the repo**: one word or regular
   expression per line (personal names, server names, home addresses).
   It is never committed, so the words themselves are never published.
3. Make the public tree:

   ```sh
   scripts/public-tree.sh ../arcadarr-public --check-words ~/private-words.txt --message "Arcadarr 0.11.0"
   ```

   It takes the committed files at HEAD (never uncommitted edits), leaves
   out what `.public-exclude` lists, stops if any file contains a word
   from the list, and makes one commit as Mr. Justin Studio. Set
   `PUBLIC_NAME` / `PUBLIC_EMAIL` to use another public identity.
4. Read the summary it prints: the file count and the commit identity.
5. Create the empty public repository on GitHub (no README, no license,
   so the first push is the only history).
6. Push the public tree:

   ```sh
   git -C ../arcadarr-public remote add origin git@github.com:mrjustinstudio/arcadarr.git
   git -C ../arcadarr-public push -u origin main
   ```

7. After the first release has pushed the image, run
   `scripts/make-public.sh --verify` to make the ghcr.io package public and
   turn on GitHub Pages for the Helm chart.

## Later releases

1. Work and commit in the private repo as usual.
2. Bring the changes over to the public repo as new commits made with the
   public identity (the public tree's repo has it set in its own git
   config), for example by running `scripts/public-tree.sh` into a scratch
   folder and copying its files over the public checkout.
3. Tag the release in the public repo (`vX.Y.Z`, matching
   `backend/arcadarr/__init__.py`). `release.yml` runs the tests, checks the
   tag against the version, and only then builds.

## Homebrew

The Homebrew formula in `dist/homebrew/arcadarr.rb` is a template. The
release workflow fills in the sdist's address and checksum and has
Homebrew write the dependency list, and only runs once the
`homebrew-arcadarr` tap repo and its `HOMEBREW_TAP_DEPLOY_KEY` secret
exist. It needs the release's sdist to be downloadable, so it works from
the public repo only.
