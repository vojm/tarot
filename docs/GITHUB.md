# Publish and iterate on GitHub

Review the extracted project. From its root, these commands create a new **private** repo using the signed-in GitHub CLI account. Replace the repo name if it is already in use.

```powershell
gh auth login
git init -b main
git add .
git diff --cached --stat
git commit -m "Start The Tarot Club"
gh repo create tarot-club --private --source=. --remote=origin --push
```

GitHub renders the diagrams directly in Markdown. See [GitHub diagram formatting](https://docs.github.com/en/get-started/writing-on-github/working-with-advanced-formatting/creating-diagrams).

Use an issue for any change to a role or workflow. Link the pull request to that issue and keep evidence beside the proposed change. Add GitHub Projects when it helps you track multiple active tickets. Start with **Backlog**, **Ready**, **Active**, **Needs decision**, and **Ready for review**. Record sprint outcomes using [the evaluation template](EVALUATION.md) and update the roadmap when results justify it.

The archive contains the source and documentation for a first push. The bundled package is unlicensed. Choose a license before offering it for public reuse.
