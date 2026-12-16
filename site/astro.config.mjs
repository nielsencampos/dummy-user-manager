import { readdirSync } from 'node:fs';
import { join } from 'node:path';
import starlight from '@astrojs/starlight';
import { defineConfig } from 'astro/config';
import { base, locales, repositoryUrl, site } from './settings.mjs';

const group = (en, pt, es) => ({ label: en, translations: { 'pt-BR': pt, es } });

// The menu has two groups for the pages of docs/. The guides are chosen by hand, in the order of the README. Every other page
// that prepare.mjs wrote goes to "How it is made", so a new one shows up by itself and no page is left out or in both. A guide
// that no longer exists fails the build.
const guides = ['api-reference', 'upgrading', 'switch-database', 'switch-database-kubernetes', 'mcp-server', 'eks-rds', 'infrastructure', 'template'];
const others = readdirSync(join(import.meta.dirname, 'src/content/docs/docs'))
  .map((file) => file.replace(/\.md$/, ''))
  .filter((page) => !guides.includes(page))
  .sort();
const pages = (names) => names.map((name) => `docs/${name}`);

export default defineConfig({
  site,
  base,
  trailingSlash: 'always',
  integrations: [
    starlight({
      title: 'Dummy User Manager',
      logo: { src: '../assets/duck.svg', alt: '' },
      locales: Object.fromEntries(Object.entries(locales).map(([key, { label, lang }]) => [key, { label, lang }])),
      social: [{ icon: 'github', label: 'GitHub', href: repositoryUrl }],
      customCss: ['./src/site.css'],
      components: { MarkdownContent: './src/components/MarkdownContent.astro' },
      sidebar: [
        {
          ...group('Use it', 'Para usar', 'Para usarlo'),
          items: [{ slug: 'readme', ...group('Install and use', 'Instalar e usar', 'Instalar y usar') }, ...pages(guides)],
        },
        { ...group('How it is made', 'Como é feito', 'Cómo está hecho'), items: pages(others) },
        { ...group('Decisions', 'Decisões', 'Decisiones'), collapsed: true, items: [{ autogenerate: { directory: 'adr' } }] },
        { ...group('Releases', 'Releases', 'Releases'), collapsed: true, items: [{ autogenerate: { directory: 'releases' } }] },
        { ...group('Community', 'Comunidade', 'Comunidad'), items: ['contributing', 'security', 'code-of-conduct'] },
      ],
    }),
  ],
});
