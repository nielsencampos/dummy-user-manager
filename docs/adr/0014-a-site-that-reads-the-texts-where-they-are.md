# 14. A site that reads the texts where they are

**English** · [Português (Brasil)](0014-a-site-that-reads-the-texts-where-they-are.pt-BR.md) · [Español (Latinoamérica)](0014-a-site-that-reads-the-texts-where-they-are.es-419.md)

**Accepted**, in 4.0.0 · [All decisions](README.md)

## The situation

The docs read well on GitHub, but there is no search, no menu, and no way to change the language of a page without looking for the link. A site gives all that. It also brings a risk that every project knows: two copies of the same
text, and one of them old.

## The options

- **No site.** Nothing to keep. GitHub already shows the files.
- **Docusaurus.** Complete, and it wants each language in a folder of its own: copies, or moving every text.
- **Hugo.** One program, no packages, and it understands file names such as `xok.pt-BR.md`. The look would be our work.
- **Starlight.** Made for documentation, with the search, the menu, the languages and the dark theme ready. It wants a title written in a special way in each file, a folder for each language, and brings about 300 packages from npm.

## The decision

Starlight, with its own look and our colors. The site adapts to the texts, and never the other way around: they have nothing in them that only the site knows. A small script, [`site/prepare.mjs`](../../site/prepare.mjs), makes the pages
during the build, from the files of the repository. Git ignores what it writes, so there is no second copy to get old.

The CI builds the site on every change, follows every link as a visitor would, and draws every diagram in a real browser. Only a version publishes it: what is online never describes something that nobody can install yet.

## What it costs, and what it gives

- **One text, in two places to read it.** A new page in `docs/` shows up on the site by itself.
- **Node and some 300 packages**, for a project that had neither. They are locked, used only to build the site, and none reaches an image. Each one is still somebody else's code running in our CI.
- **The script is ours.** When Starlight changes how it reads a page, we are the ones who fix it.
- **A typo fixed today goes online with the next version**, and on GitHub right away.
