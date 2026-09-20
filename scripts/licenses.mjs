// Retain source attributions and installed runtime licenses in the static build.
import {
  existsSync,
  readFileSync,
  readdirSync,
  writeFileSync,
  mkdirSync,
  copyFileSync,
} from 'node:fs'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../', import.meta.url))
const dist = resolve(root, 'dist')
const lock = JSON.parse(readFileSync(resolve(root, 'package-lock.json'), 'utf8'))
const sections = [
  'File Nest — frontend runtime dependency notices.\nVersions follow package-lock.json.',
]

for (const [path, entry] of Object.entries(lock.packages)) {
  if (!path.startsWith('node_modules/') || entry.dev) continue
  const directory = resolve(root, path)
  if (!existsSync(resolve(directory, 'package.json'))) continue
  const pkg = JSON.parse(readFileSync(resolve(directory, 'package.json'), 'utf8'))
  const files = readdirSync(directory, { withFileTypes: true }).filter(
    (file) => file.isFile() && /^(?:LICEN[CS]E|COPYING|NOTICE)(?:[.-].*)?$/i.test(file.name),
  )
  const repo = typeof pkg.repository === 'string' ? pkg.repository : pkg.repository?.url
  const author = typeof pkg.author === 'string' ? pkg.author : pkg.author?.name
  const metadata = [
    pkg.name + '@' + pkg.version,
    'Declared license: ' + pkg.license,
    repo,
    author,
  ].filter(Boolean)
  sections.push(
    metadata.join('\n') +
      '\n\n' +
      (files.length
        ? files
            .map((file) => file.name + '\n' + readFileSync(resolve(directory, file.name), 'utf8'))
            .join('\n\n')
        : 'The installed package declares the license above but does not ship a license text file. See the upstream repository and package metadata.'),
  )
}

mkdirSync(resolve(dist, 'licenses'), { recursive: true })
for (const file of readdirSync(resolve(root, 'licenses')))
  copyFileSync(resolve(root, 'licenses', file), resolve(dist, 'licenses', file))
for (const file of ['LICENSE', 'THIRD_PARTY_NOTICES.md'])
  copyFileSync(resolve(root, file), resolve(dist, file))
writeFileSync(
  resolve(dist, 'THIRD_PARTY_LICENSES.txt'),
  sections.join('\n\n' + '='.repeat(72) + '\n\n'),
)
console.log('Third-party notices and installed runtime licenses included in dist/.')
