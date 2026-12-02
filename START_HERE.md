# Start here: every step, in order, going through GitHub

**One package.** This folder is the package. It goes to GitHub as one repository and comes down as
one ZIP. Inside it the same front UI is carried in three forms, for three ways of getting through
the last door into Advana FM. You use one of them:

| Form | Folder | Use it when |
|---|---|---|
| Plain files | `app/` and everything beside it | Git works all the way into Advana FM (GitLab) |
| Upload pack | `upload-pack/`, 6 files | Only the Databricks upload dialog works |
| Paste kit | `paste-kit/`, 28 text files | Only copy and paste works |

Keep this package in its own repository. Do not put it into the hackathon submission repository.

---

## Part 1. Home computer to GitHub (once, about 5 minutes)

**Step 1. Create an empty repository.**
- Where: github.com, signed in to the account you use for this work.
- How: **New repository**. These steps use the name `frontui` under the account `llmlocalai`.
  Choose **Private**. Leave "Add a README", ".gitignore" and "license" all unchecked.
- You should see: an empty repository page showing its address,
  `https://github.com/llmlocalai/frontui.git`.
- Why private: `AGENTS.md` and the prompts describe the state of the Advana FM environment. Whether
  that may sit on GitHub at all is your call under your office's rules.

**Step 2. Push this folder.**
- Where: PowerShell on the home computer.
- How:

```powershell
cd C:\Users\Peter-HP\git\GSAHackathon\advana-fm-front-ui
git init
git rev-parse --show-toplevel
```

- Stop and read that last line. It must end in `GSAHackathon/advana-fm-front-ui`. The folder
  `C:\Users\Peter-HP\git` is itself a Git repository, so without the `git init` here every Git
  command would act on that outer repository. If the line shows the outer folder, do not go on.
- `git init` takes no folder name. `git init init` creates a stray folder named `init` with an
  empty repository in it, and `git add .` then fails with "does not have a commit checked out".
  If that folder exists, remove it: `Remove-Item -Recurse -Force .\init`
- Then:

```powershell
git add .
git commit -m "Air Carrier front UI package for Advana FM (source e36547f)"
git branch -M main
git remote add origin https://github.com/llmlocalai/frontui.git
git push -u origin main
```

- If the push is rejected because the repository already holds files (a README or license that
  GitHub added), do not merge. Delete that repository on GitHub, create it again with all three
  boxes unchecked, and run the push line again.
- If Git says `remote origin already exists`, run
  `git remote set-url origin https://github.com/llmlocalai/frontui.git` and push again.

- If Git asks who you are, run these two lines and repeat the commit:
  `git config user.name "Your Name"` and `git config user.email "you@example.com"`.
- You should see on the GitHub page: the folders `app`, `backend`, `checks`, `config`, `merge`,
  `paste-kit`, `prompts`, `tools`, `upload-pack`, and in `upload-pack` the file `front_ui.tar.gz`
  at about 7 MB.
- The file `.gitattributes` in this folder tells Git never to change line endings. Leave it in place.
  Every file is checked by sha256 later, and a changed line ending would fail that check.

## Part 2. GitHub to the work computer

**Step 3. Download.**
- Where: the work computer, a browser on the repository page.
- How: **Code**, then **Download ZIP**. Unzip it. The folder is named `frontui-main`.
- A private repository needs you signed in to GitHub on that computer. If that is not allowed
  there, the choices are to make the repository public for the download, or to carry the ZIP by
  whatever transfer your office approves.

**Step 4. Check the download (only if Python is on that computer).**
- How: in the unzipped folder, `python tools\verify_tree.py app`
- You should see: `RESULT: PASS, the folder matches the manifest`. With no Python there, skip this.
  The same check runs again inside Databricks.

## Part 3. Into Advana FM. Take the first way that your environment allows

**Step 5A. Through GitLab (best: nothing is rebuilt).**
- Where: the work computer, in your clone of the GitLab repository that the Dragon pipeline uses.
- How:

```powershell
cd <your clone of the Advana FM GitLab repository>
git checkout -b front-ui-package
Copy-Item -Recurse "<unzipped>\frontui-main" .\advana-fm-front-ui
git add advana-fm-front-ui
git commit -m "Add Air Carrier front UI package (source e36547f)"
git push -u origin front-ui-package
```

- Then in Databricks: **Workspace**, open the Git folder of that repository, pull, switch to the
  branch `front-ui-package`.
- You should see: the folder `advana-fm-front-ui` in the workspace with `app/templates` holding
  29 `.html` files.
- Do not merge this branch into the branch the pipeline deploys. Prompt 1 or 1M prepares that.
- The package path for every later step is `<git folder>/advana-fm-front-ui`.

**Step 5B. Through the Databricks upload dialog (6 files).**
- Where: Databricks, **Workspace**, your home folder. Create a folder `front-ui-upload`.
- How: in that folder choose **Import**, then **File**, and select these six files from the
  unzipped `upload-pack` folder: `install_front_ui.py`, `pack_info.json`,
  `front_ui.part01.b64.txt`, `front_ui.part02.b64.txt`, `front_ui.part03.b64.txt`,
  `front_ui.part04.b64.txt`. Then open the notebook `install_front_ui`, attach any cluster, **Run all**.
- You should see, in the last output: `RESULT: PASS, app/ matches the manifest byte for byte`.
- The six files carry the whole package: the app, the prompts, the probe, the tools.
- The package path for every later step is `<your home>/front-ui-upload/installed`.

**Step 5C. By copy and paste only.**
- Open `paste-kit/README.md` in the unzipped folder and follow its six lines. In short: one
  notebook in an empty workspace folder; paste `unit_000_bootstrap.txt` into a cell and run; paste
  `commands_cell.txt` into a second cell; then one unit at a time into a third cell. Each unit says
  `unit NNN ok` and names the next one needed. When done, run `finish()` in the commands cell.
- The package path for every later step is `<notebook folder>/advana-fm-front-ui`.

## Part 4. Inside Databricks, with Genie Code

Open Genie Code, choose **Agent** mode, attach a running classic cluster. In each line below,
`<path>` is the package path from step 5.

**Step 6. Find the inputs.**
- Type: `Read <path>/prompts/0_find_inputs.genie.md and carry it out.`
- It changes nothing. It writes `<path>/prompts/INPUTS.md`.
- You do: open `INPUTS.md`, correct any wrong value, answer its open items, and change the status
  line to `CONFIRMED by Peter on <date>`.

**Step 7. Put the front UI in place. Choose one.**
- If the legacy version can be set aside whole, type:
  `Read <path>/prompts/1_front_ui_swap.genie.md and carry it out.`
- If the legacy holds work to keep (a pipeline setup that deploys, backend scripts, a connection
  that works, files you built by hand), type:
  `Read <path>/prompts/1M_merge_legacy.genie.md and carry it out.`
- Either one stops and shows you what it found before it changes anything. Answer `go`, or
  correct it. Prompt 1M then asks you one decision at a time. To resume it another day, type the
  same line again.

**Step 8. Deploy.**
- Genie Code prepares a branch and a commit. You push the branch and run the Dragon pipeline the
  way you normally do.

**Step 9. Check the deployed app, in your browser.**

| Open | You should see |
|---|---|
| `<app-url>/healthz` | `ok` |
| `<app-url>/api/_diag` | 29 template names, all ending `.html` |
| `<app-url>/` | The stack page, styled, with the full menu |
| `<app-url>/api/live` | `"live": false`, with the reason that no warehouse is bound. Correct at this step |

**Step 10. Connect the backend.**
- Type: `Read <path>/prompts/2_backend_connect.genie.md and carry it out.`
- You do: paste the text of `<app-url>/api/live` when it asks; read its report at the first stop
  and answer `go`; send the permission requests it writes for you.

**Step 11. Build the document knowledge base.**
- Type: `Read <path>/prompts/3_rag_corpus_build.genie.md and carry it out.`
- You do: put the PDFs where step 6 said they should go, if it did not find them; write 30 real
  questions when it asks; check the 50 sampled facts it shows after the pilot.

---

If a step does not show what it says you should see, stop there. Prompt 1 has a table of the
common deployment failures and their fixes, and every prompt's report says what it needs from you.
