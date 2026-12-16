// Makes the pages of the site from the texts of the repository, which stay the only copy in git:
// everything written here is ignored by it. A text needs nothing special. It reads well on GitHub,
// and what the site wants (a title, a folder for each language, its own links) is added here.

import { cpSync, existsSync, globSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { base, locales, repositoryUrl, version } from './settings.mjs';

const ROOT = join(import.meta.dirname, '..');
const PAGES = join(import.meta.dirname, 'src/content/docs');
const PUBLIC = join(import.meta.dirname, 'public');
const HOME = 'site/home.md';
const LEFT_OUT = new Set(['docs/plan-4.0.md']); // Temporary: the release deletes it.

const LANGUAGE = /\.(pt-BR|es-419)\.md$/;
const CODE = /(^[ \t]*```[\s\S]*?^[ \t]*```[ \t]*$|`[^`]*`)/m;
const DIAGRAM = /^```mermaid\n([\s\S]*?)^```$/gm;

/** Every English text that the site shows, by its path in the repository. */
const texts = globSync(['README.md', 'CONTRIBUTING.md', 'SECURITY.md', 'CODE_OF_CONDUCT.md', HOME, 'docs/**/*.md'], { cwd: ROOT })
  .filter((path) => !LANGUAGE.test(path) && !LEFT_OUT.has(path));

/** The address of each text inside a language: `docs/adr/README.md` is `adr`. */
const slugs = new Map(texts.map((path) => [path, slugOf(path)]));

function slugOf(path) {
  if (path === HOME) return '';

  return path
    .replace(/^docs\/(adr|releases)\//, '$1/')
    .replace(/\.md$/, '')
    .replace(/\/README$/, '/index')
    .toLowerCase()
    .replaceAll('_', '-');
}

const pageUrl = (slug, locale) =>
  `${[base, locales[locale].path, slug.replace(/(^|\/)index$/, '')].filter(Boolean).join('/')}/`;

/** Where a link of a text goes on the site: to its page, to an image, or to the file on GitHub. */
function resolve(link, from, locale, isImage) {
  if (/^([a-z][a-z0-9+.-]*:|\/\/|#)/i.test(link)) return link;

  // The pages of GitHub itself, such as the form of SECURITY.md.
  if (/^\.\.\/\.\.\/(security|issues)(\/|$)/.test(link) && dirname(from) === '.') return repositoryUrl + link.slice(5);

  const [file, anchor] = decodeURI(link).split('#');
  const path = relative(ROOT, join(ROOT, dirname(from), file));
  const hash = anchor ? `#${anchor}` : '';
  const english = path.replace(LANGUAGE, '.md');

  if (!existsSync(join(ROOT, path))) throw new Error(`${from}: broken link: ${link}`);

  // The line of languages of the home page is the only link that leaves a language.
  if (english === HOME) locale = Object.keys(locales).find((key) => path === HOME.replace('.md', `${locales[key].suffix}.md`));

  if (slugs.has(english)) return pageUrl(slugs.get(english), locale) + hash;

  if (isImage) {
    cpSync(join(ROOT, path), join(PUBLIC, path));

    return `${base}/${path}`;
  }

  return `${repositoryUrl}/blob/${version}/${path}${hash}`;
}

function convert(text, from, locale) {
  const html = (code) => code.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');

  return text
    .replace(DIAGRAM, (_, code) => `<pre class="mermaid">\n${html(code)}</pre>`)
    .split(CODE)
    .map((part, index) =>
      index % 2 // What CODE captured.
        ? part
        : part
            .replace(/(!\[[^\]]*)?\]\(([^)\s]+)\)/g, (_, image = '', link) => `${image}](${resolve(link, from, locale, image !== '')})`)
            .replace(/\b(src|href)="([^"]+)"/g, (_, name, link) => `${name}="${resolve(link, from, locale, name === 'src')}"`),
    )
    .join('');
}

rmSync(PAGES, { recursive: true, force: true });
rmSync(PUBLIC, { recursive: true, force: true });
mkdirSync(PUBLIC, { recursive: true });
cpSync(join(ROOT, 'assets/duck.svg'), join(PUBLIC, 'favicon.svg'));

for (const english of texts) {
  for (const [locale, { path: folder, suffix }] of Object.entries(locales)) {
    const from = english.replace(/\.md$/, `${suffix}.md`);

    if (!existsSync(join(ROOT, from))) continue; // Starlight shows the English page, and says so.

    const slug = slugs.get(english);
    const source = readFileSync(join(ROOT, from), 'utf8');
    const title = source.match(/^# (.+)$/m)[1].replaceAll('`', '');
    const text = source.replace(/^# .+$/m, '');
    // The site has a menu for the languages, but not on the home page of a phone: there the line stays.
    const body = convert(english === HOME ? text : text.replace(/^.*(?:\*\*English\*\*|\[English\]\().*$/m, ''), from, locale);
    const page = join(PAGES, folder, `${slug || 'index'}.md`);

    mkdirSync(dirname(page), { recursive: true });
    writeFileSync(page, frontMatter({ title, from, slug: [folder, slug.replace(/(^|\/)index$/, '')].filter(Boolean).join('/') }, body));
  }
}

function frontMatter({ title, from, slug }, body) {
  const fields = { title, slug, editUrl: `${repositoryUrl}/edit/main/${from}` };

  if (from.startsWith('site/home')) {
    // The first paragraph goes below the title, and the first list becomes the buttons.
    const [tagline] = body.match(/^\w.+$/m);
    const buttons = [...body.matchAll(/^- \[(.+)\]\((.+)\)$/gm)];

    Object.assign(fields, {
      template: 'splash',
      editUrl: false,
      hero: {
        tagline,
        image: { html: `<img src="${base}/favicon.svg" alt="" style="width: min(70%, 25rem); margin-inline: auto">` },
        actions: buttons.map(([, text, link], index) => ({ text, link, variant: index ? 'minimal' : 'primary' })),
      },
    });
    body = body.replace(tagline, '').replace(/^- \[.+$/gm, '');
  }

  return `---\n${JSON.stringify(fields)}\n---\n${body}`;
}

console.log(`${texts.length} texts, for ${base || '/'} at ${version}.`);
