import starlight from '@astrojs/starlight';
import { defineConfig } from 'astro/config';
import { base, locales, repositoryUrl, site } from './settings.mjs';

const group = (en, pt, es) => ({ label: en, translations: { 'pt-BR': pt, es } });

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
      // The menu follows the folders, so a new page shows up by itself.
      sidebar: [
        { slug: 'readme', ...group('Install and use', 'Instalar e usar', 'Instalar y usar') },
        { ...group('How it is made', 'Como é feito', 'Cómo está hecho'), items: [{ autogenerate: { directory: 'docs' } }] },
        { ...group('Decisions', 'Decisões', 'Decisiones'), collapsed: true, items: [{ autogenerate: { directory: 'adr' } }] },
        { ...group('Releases', 'Releases', 'Releases'), collapsed: true, items: [{ autogenerate: { directory: 'releases' } }] },
        { ...group('Community', 'Comunidade', 'Comunidad'), items: ['contributing', 'security', 'code-of-conduct'] },
      ],
    }),
  ],
});
