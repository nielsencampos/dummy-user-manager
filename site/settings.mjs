// What the site needs to know about where it lives. No owner is written in the repository: GitHub Actions says
// it, and on a computer it comes from the remote, so a project made from the template needs no change here.

import { execFileSync } from 'node:child_process';

const remote = () => {
  try {
    return execFileSync('git', ['remote', 'get-url', 'origin'], { encoding: 'utf8', stdio: 'pipe' }).match(/([^/:]+\/[^/]+?)(\.git)?\s*$/)[1];
  } catch {
    return 'owner/repository';
  }
};

const [owner, repository] = (process.env.GITHUB_REPOSITORY ?? remote()).split('/');

export const repositoryUrl = `https://github.com/${owner}/${repository}`;
export const site = `https://${owner.toLowerCase()}.github.io`;
export const base = `/${repository}`;

// Links to the code go to the version that the site describes: the tag, when a tag publishes it.
export const version = process.env.GITHUB_REF_TYPE === 'tag' ? process.env.GITHUB_REF_NAME : 'main';

export const locales = {
  root: { path: '', suffix: '', label: 'English', lang: 'en' },
  'pt-br': { path: 'pt-br', suffix: '.pt-BR', label: 'Português (Brasil)', lang: 'pt-BR' },
  // Plain `es` as the language: Starlight has its own words in it, and none in es-419.
  'es-419': { path: 'es-419', suffix: '.es-419', label: 'Español (Latinoamérica)', lang: 'es' },
};
