import fs from 'node:fs'
import process from 'node:process'
import { createClient, http } from 'viem'
import { tempo } from 'viem/chains'
import { Account as TempoAccount, tempoActions } from 'viem/tempo'

export const RPC_URL = 'https://rpc.presto.tempo.xyz'
export const EXPLORER_URL = 'https://explore.mainnet.tempo.xyz'
export const CHAIN_ID = 4217
export const ENV_PATH = new URL('../.env', import.meta.url)

const PROFILE_NAME_RE = /^[a-z][a-z0-9]*$/
const PROFILE_ENV_RE =
  /^TEMPO_WALLET_([A-Z][A-Z0-9]*)_(ADDRESS|PRIVATE_KEY|MODE|SIGNING_MODE|LABEL)$/
const ADDRESS_RE = /^0x[a-fA-F0-9]{40}$/
const PRIVATE_KEY_RE = /^0x[a-fA-F0-9]{64}$/

const MODE_ALIASES = {
  root: 'root',
  access: 'access_key',
  access_key: 'access_key',
  recipient: 'recipient_only',
  recipient_only: 'recipient_only',
  address_only: 'recipient_only',
  read_only: 'recipient_only',
}

export function fatal(message) {
  console.error(`error: ${message}`)
  process.exit(1)
}

export function loadDotenv() {
  if (!fs.existsSync(ENV_PATH)) return
  const content = fs.readFileSync(ENV_PATH, 'utf8')
  for (const rawLine of content.split(/\r?\n/)) {
    const line = rawLine.trim()
    if (!line || line.startsWith('#') || !line.includes('=')) continue
    const [key, ...rest] = line.split('=')
    process.env[key.trim()] ||= rest.join('=').trim().replace(/^['"]|['"]$/g, '')
  }
}

function cleanEnvValue(value) {
  return String(value || '').trim().split(/\s+/)[0] || ''
}

export function normalizeProfileToken(wallet) {
  const value = cleanEnvValue(wallet).toLowerCase()
  if (!PROFILE_NAME_RE.test(value)) {
    fatal(`invalid wallet profile '${wallet}'. expected values like main, a, b, c`)
  }
  return value
}

export function parseWalletProfiles(rawValue) {
  const wallets = []
  for (const item of String(rawValue).split(',')) {
    if (!item.trim()) continue
    const profile = normalizeProfileToken(item)
    if (!wallets.includes(profile)) wallets.push(profile)
  }
  return wallets
}

export function normalizeAddress(address, label = 'address') {
  const value = cleanEnvValue(address)
  if (!ADDRESS_RE.test(value)) fatal(`invalid ${label}: ${address}`)
  return value.toLowerCase()
}

export function normalizePrivateKey(privateKey, label = 'private key') {
  const value = cleanEnvValue(privateKey)
  if (!PRIVATE_KEY_RE.test(value)) {
    fatal(`invalid ${label}; expected 0x-prefixed 32-byte hex`)
  }
  return value.toLowerCase()
}

function getDiscoveredProfiles() {
  const wallets = []
  for (const key of Object.keys(process.env)) {
    const match = key.match(PROFILE_ENV_RE)
    if (!match) continue
    const profile = match[1].toLowerCase()
    if (!wallets.includes(profile)) wallets.push(profile)
  }
  return wallets.sort()
}

export function getWalletProfiles() {
  const explicit = process.env.TEMPO_WALLET_PROFILES?.trim()
  if (explicit) {
    const wallets = parseWalletProfiles(explicit)
    if (wallets.length === 0) fatal('TEMPO_WALLET_PROFILES is set but empty')
    return wallets
  }

  const discovered = getDiscoveredProfiles()
  if (discovered.length > 0) return discovered
  return []
}

export function normalizeWalletName(wallet) {
  const value = normalizeProfileToken(wallet)
  const wallets = getWalletProfiles()
  if (wallets.length === 0) {
    fatal(
      'no wallet profiles configured. Set TEMPO_WALLET_PROFILES and explicit ' +
        'TEMPO_WALLET_<PROFILE>_ADDRESS values in .env.',
    )
  }
  if (!wallets.includes(value)) {
    fatal(`invalid wallet profile '${wallet}'. valid profiles: ${wallets.join(', ')}`)
  }
  return value
}

export function walletEnvKey(wallet, field) {
  return `TEMPO_WALLET_${normalizeWalletName(wallet).toUpperCase()}_${field}`
}

function getProfileEnvValue(wallet, field) {
  const profile = normalizeWalletName(wallet).toUpperCase()
  const candidates =
    field === 'MODE'
      ? [
          `TEMPO_WALLET_${profile}_MODE`,
          `TEMPO_WALLET_${profile}_SIGNING_MODE`,
        ]
      : [walletEnvKey(wallet, field)]

  for (const candidate of candidates) {
    const value = process.env[candidate]?.trim()
    if (value) return value
  }
  return ''
}

function normalizeSigningMode(rawMode, hasPrivateKey) {
  if (!rawMode) return hasPrivateKey ? 'root' : 'recipient_only'
  const key = rawMode.trim().toLowerCase().replace(/[\s-]+/g, '_')
  const mode = MODE_ALIASES[key]
  if (!mode) {
    fatal(
      `invalid signing mode '${rawMode}'. valid values: root, access_key, recipient_only`,
    )
  }
  return mode
}

export function getWalletProfile(wallet) {
  const profile = normalizeWalletName(wallet)
  const rawAddress = getProfileEnvValue(profile, 'ADDRESS')
  if (!rawAddress) fatal(`${walletEnvKey(profile, 'ADDRESS')} is not set`)

  const address = normalizeAddress(rawAddress, `${profile} address`)
  const rawPrivateKey = getProfileEnvValue(profile, 'PRIVATE_KEY')
  const hasPrivateKey = Boolean(rawPrivateKey)
  const signingMode = normalizeSigningMode(getProfileEnvValue(profile, 'MODE'), hasPrivateKey)

  let privateKey = null
  let derivedSignerAddress = null
  let accessKeyAddress = null

  if (hasPrivateKey) {
    privateKey = normalizePrivateKey(rawPrivateKey, `${profile} private key`)
    derivedSignerAddress = TempoAccount.fromSecp256k1(privateKey).address.toLowerCase()

    if (signingMode === 'root' && derivedSignerAddress !== address) {
      fatal(
        `${walletEnvKey(profile, 'ADDRESS')} does not match the configured private key. ` +
          `Use MODE=access_key if ADDRESS is a wallet.tempo.xyz account and PRIVATE_KEY is its delegated access key.`,
      )
    }

    if (signingMode === 'access_key') accessKeyAddress = derivedSignerAddress
  } else if (signingMode !== 'recipient_only') {
    fatal(`${walletEnvKey(profile, 'PRIVATE_KEY')} is not set`)
  }

  return {
    profile,
    address,
    privateKey,
    signingMode,
    hasPrivateKey,
    canSign: Boolean(privateKey) && signingMode !== 'recipient_only',
    derivedSignerAddress,
    accessKeyAddress,
    label: getProfileEnvValue(profile, 'LABEL') || profile,
  }
}

export function getAddressWalletProfiles() {
  return getWalletProfiles().filter((wallet) => {
    const rawAddress = getProfileEnvValue(wallet, 'ADDRESS')
    return Boolean(rawAddress)
  })
}

export function getSigningWalletProfiles() {
  return getWalletProfiles().filter((wallet) => getWalletProfile(wallet).canSign)
}

export function getDefaultWalletName({ requireSigner = false } = {}) {
  const candidates = requireSigner
    ? getSigningWalletProfiles()
    : getAddressWalletProfiles()

  if (candidates.length === 0) {
    fatal(
      requireSigner
        ? 'no signing wallet profiles configured'
        : 'no wallet profiles with an address configured',
    )
  }

  const rawDefault = process.env.TEMPO_DEFAULT_WALLET?.trim()
  if (rawDefault && PROFILE_NAME_RE.test(rawDefault.toLowerCase())) {
    const normalized = rawDefault.toLowerCase()
    if (candidates.includes(normalized)) return normalized
  }

  return candidates[0]
}

export function getConfigWarnings() {
  const warnings = []
  const rawDefault = process.env.TEMPO_DEFAULT_WALLET?.trim()
  if (rawDefault && !PROFILE_NAME_RE.test(rawDefault.toLowerCase())) {
    warnings.push(
      `TEMPO_DEFAULT_WALLET=${rawDefault} is invalid and will be ignored. ` +
        `Use a single explicit profile name such as main.`,
    )
  }
  return warnings
}

export function getWalletAddress(wallet) {
  return getWalletProfile(wallet).address
}

export function createTempoAccount(wallet) {
  if (!wallet.canSign) {
    fatal(`wallet profile '${wallet.profile}' cannot sign transactions`)
  }

  if (wallet.signingMode === 'access_key') {
    return TempoAccount.fromSecp256k1(wallet.privateKey, { access: wallet.address })
  }

  return TempoAccount.fromSecp256k1(wallet.privateKey)
}

export function createTempoClientForProfile(walletName) {
  const wallet = getWalletProfile(walletName)
  const account = createTempoAccount(wallet)
  const client = createClient({
    account,
    chain: tempo,
    transport: http(RPC_URL),
  }).extend(tempoActions())

  return {
    client,
    wallet: {
      ...wallet,
      accountAddress: account.address.toLowerCase(),
      accessKeyAddress: account.accessKeyAddress
        ? account.accessKeyAddress.toLowerCase()
        : wallet.accessKeyAddress,
    },
  }
}
