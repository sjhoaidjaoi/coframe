import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const repositoryRoot = path.resolve(here, '..', '..')
const upstreamRoot = path.join(repositoryRoot, '.tools', 'freecut-upstream')
const lock = JSON.parse(fs.readFileSync(path.join(upstreamRoot, 'package-lock.json'), 'utf8'))
const rootPackage = JSON.parse(fs.readFileSync(path.join(upstreamRoot, 'package.json'), 'utf8'))
const directNames = new Set([
  ...Object.keys(rootPackage.dependencies ?? {}),
  ...Object.keys(rootPackage.devDependencies ?? {}),
])

const packages = []
for (const [lockPath, locked] of Object.entries(lock.packages ?? {})) {
  if (!lockPath.startsWith('node_modules/')) continue
  const packageJsonPath = path.join(upstreamRoot, lockPath, 'package.json')
  if (!fs.existsSync(packageJsonPath)) continue
  const installed = JSON.parse(fs.readFileSync(packageJsonPath, 'utf8'))
  packages.push({
    name: installed.name ?? locked.name ?? lockPath.slice('node_modules/'.length),
    version: installed.version ?? locked.version ?? null,
    license:
      typeof installed.license === 'string'
        ? installed.license
        : Array.isArray(installed.licenses)
          ? installed.licenses.map((item) => item.type ?? item).join(' OR ')
          : null,
    direct: directNames.has(installed.name),
    dev: Boolean(installed.dev),
    optional: Boolean(installed.optional),
  })
}

packages.sort((left, right) =>
  left.name.localeCompare(right.name) || left.version.localeCompare(right.version),
)

const licenseCounts = {}
for (const item of packages) {
  const key = item.license ?? 'MISSING'
  licenseCounts[key] = (licenseCounts[key] ?? 0) + 1
}

const output = {
  schema_version: 'coframe.r001-npm-license-audit/v1',
  upstream: {
    repository: 'https://github.com/walterlow/freecut.git',
    package_name: rootPackage.name,
    package_version: rootPackage.version,
    package_manager: rootPackage.packageManager,
    lockfile_version: lock.lockfileVersion,
  },
  summary: {
    installed_packages: packages.length,
    direct_packages: packages.filter((item) => item.direct).length,
    missing_license_count: packages.filter((item) => item.license === null).length,
    license_counts: Object.fromEntries(
      Object.entries(licenseCounts).sort(([left], [right]) => left.localeCompare(right)),
    ),
  },
  packages,
}

process.stdout.write(`${JSON.stringify(output, null, 2)}\n`)
