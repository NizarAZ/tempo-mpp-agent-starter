import process from 'node:process'
import fs from 'node:fs'
import path from 'node:path'
import { parseUnits } from 'viem'
import {
  CHAIN_ID,
  EXPLORER_URL,
  createTempoClientForProfile,
  fatal,
  getConfigWarnings,
  getDefaultWalletName,
  loadDotenv,
  normalizeAddress,
} from './tempo_profiles.mjs'

const TOKENS = {
  pathusd: {
    name: 'pathUSD',
    address: '0x20c0000000000000000000000000000000000000',
    decimals: 6,
  },
  'usdc.e': {
    name: 'USDC.e',
    address: '0x20c000000000000000000000b9537d11c60e8b50',
    decimals: 6,
  },
  usdt0: {
    name: 'USDT0',
    address: '0x20c00000000000000000000014f22ca97301eb73',
    decimals: 6,
  },
  frxusd: {
    name: 'frxUSD',
    address: '0x20c0000000000000000000003554d28269e0f3c2',
    decimals: 6,
  },
  cusd: {
    name: 'cUSD',
    address: '0x20c0000000000000000000000520792dcccccccc',
    decimals: 6,
  },
  stcusd: {
    name: 'stcUSD',
    address: '0x20c0000000000000000000008ee4fcff88888888',
    decimals: 6,
  },
}

const TOKENS_BY_ADDRESS = Object.fromEntries(
  Object.values(TOKENS).map((token) => [token.address.toLowerCase(), token]),
)
const DEBUG_LOG_PATH = path.join(process.cwd(), 'logs', 'mpp_debug.log')

function pick(arr) {
  return arr[Math.floor(Math.random() * arr.length)]
}

function serialize(value) {
  return JSON.stringify(
    value,
    (_, item) => (typeof item === 'bigint' ? item.toString() : item),
    2,
  )
}

function appendDebugLog(entry) {
  const line = `${JSON.stringify({ timestamp: new Date().toISOString(), ...entry })}\n`
  fs.mkdirSync(path.dirname(DEBUG_LOG_PATH), { recursive: true })
  fs.appendFileSync(DEBUG_LOG_PATH, line, 'utf8')
}

function formatUnits(value, decimals) {
  const divisor = 10n ** BigInt(decimals)
  const whole = value / divisor
  const fraction = value % divisor
  if (fraction === 0n) return whole.toString()
  return `${whole}.${fraction.toString().padStart(decimals, '0').replace(/0+$/, '')}`
}

function parseCsv(name) {
  const raw = process.env[name]?.trim()
  if (!raw) return []
  const values = []
  for (const item of raw.split(',')) {
    const value = item.trim()
    if (!value || values.includes(value)) continue
    values.push(value)
  }
  return values
}

function getEnvText(name) {
  return process.env[name]?.trim() || ''
}

function getTargetWalletAddress() {
  const candidate =
    process.env.TEMPO_MPP_TARGET_WALLET?.trim() ||
    process.env.TEMPO_DAILY_WALLET_ADDRESS?.trim() ||
    process.env.TEMPO_WALLET_MAIN_ADDRESS?.trim()
  if (!candidate) {
    fatal(
      'missing TEMPO_MPP_TARGET_WALLET/TEMPO_DAILY_WALLET_ADDRESS/TEMPO_WALLET_MAIN_ADDRESS for wallet-targeted MPP services',
    )
  }
  return normalizeAddress(candidate, 'MPP target wallet')
}

function getRequestContext() {
  return {
    query: getEnvText('TEMPO_MPP_QUERY'),
    input: getEnvText('TEMPO_MPP_INPUT'),
    urls: parseCsv('TEMPO_MPP_URLS'),
    objective: getEnvText('TEMPO_MPP_OBJECTIVE'),
    emailTo: parseCsv('TEMPO_MPP_EMAIL_TO'),
    emailSubject: getEnvText('TEMPO_MPP_EMAIL_SUBJECT'),
    emailText: getEnvText('TEMPO_MPP_EMAIL_TEXT'),
    imagePrompt: getEnvText('TEMPO_MPP_IMAGE_PROMPT'),
    travelOrigin: getEnvText('TEMPO_MPP_TRAVEL_ORIGIN'),
    travelDestination: getEnvText('TEMPO_MPP_TRAVEL_DESTINATION'),
    travelDate: getEnvText('TEMPO_MPP_TRAVEL_DATE'),
    shoppingQuery: getEnvText('TEMPO_MPP_SHOPPING_QUERY'),
  }
}

function getAllowedCategories() {
  return parseCsv('TEMPO_MPP_ALLOWED_CATEGORIES').map((item) => item.toLowerCase())
}

function getAllowedServices() {
  return parseCsv('TEMPO_MPP_ALLOWED_SERVICES').map((item) => item.toLowerCase())
}

function getMaxChargeRaw() {
  const raw =
    process.env.TEMPO_MPP_MAX_CHARGE?.trim() ||
    process.env.TEMPO_AGENT_MPP_MAX_CHARGE?.trim() ||
    '0.05'
  try {
    return parseUnits(raw, 6)
  } catch (error) {
    fatal(
      `invalid TEMPO_MPP_MAX_CHARGE/TEMPO_AGENT_MPP_MAX_CHARGE='${raw}'. Expected a human value like 0.01 or 0.05`,
    )
  }
}

function getAllowedCurrencies() {
  const configured = parseCsv('TEMPO_MPP_ALLOWED_CURRENCIES')
  if (configured.length === 0) {
    return new Set(Object.values(TOKENS).map((token) => token.address.toLowerCase()))
  }
  return new Set(configured.map((item) => normalizeAddress(item, 'MPP allowed currency')))
}

const RESEARCH_QUERIES = [
  'Tempo blockchain stablecoin mainnet launch 2026',
  'USDC payments machine protocol MPP Stripe',
  'Tempo DEX stablecoin swap liquidity pools',
  'TIP-20 token standard Tempo network',
  'MPP machine payments protocol AI agents',
  'stablecoin issuance Tempo TIP20 factory',
  'Tempo blockchain agentic commerce micropayments',
  'Tempo validator node architecture',
]

const CREATIVE_PROMPTS = [
  'Futuristic payment network with stablecoins flowing between AI agents, digital art',
  'Abstract blockchain visualization with USDC tokens and glowing nodes',
  'AI agent making autonomous payments on a digital marketplace, cyberpunk style',
  'Minimalist logo concept for a stablecoin payments protocol',
  'Machine-to-machine payment handshake in a neon cityscape, digital painting',
]

const EMAIL_SUBJECTS = [
  'Exploring Tempo blockchain payment capabilities',
  'MPP integration inquiry for AI agent payments',
  'Stablecoin payment infrastructure overview',
  'Tempo mainnet launch developer notes',
]

const TRAVEL_FLIGHTS = [
  { origin: 'SFO', destination: 'JFK', date: '2026-04-15' },
  { origin: 'LAX', destination: 'LHR', date: '2026-05-01' },
  { origin: 'NYC', destination: 'MIA', date: '2026-04-20' },
  { origin: 'ORD', destination: 'LAX', date: '2026-04-25' },
]

const SHOPPING_QUERIES = [
  'Tempo blockchain developer',
  'stablecoin payments engineer',
  'DeFi protocol founder',
  'AI payments infrastructure',
  'crypto fintech startup',
]

const EXTRACT_URLS = [
  'https://docs.tempo.xyz',
  'https://mpp.dev/overview',
  'https://tempo.xyz/blog/mainnet',
  'https://parallelmpp.dev',
]

const EMBEDDING_INPUTS = [
  'Tempo mainnet is live and supports machine payments via MPP.',
  'Stablecoin-native fees and deterministic finality are core Tempo features.',
  'Agents can use MPP services for search, extraction, embeddings, and automation.',
]

const FETCH_URLS = [
  'https://docs.tempo.xyz/guide/building-with-ai',
  'https://tempo.xyz/blog/mainnet',
  'https://mpp.dev/overview',
]

const MPP_SERVICES = [
  {
    name: 'brave_search',
    category: 'research',
    url: 'https://brave.mpp.paywithlocus.com/brave/web-search',
    method: 'POST',
    contentType: 'application/json',
    buildBody: (context) =>
      JSON.stringify({
        q: context.query || pick(RESEARCH_QUERIES),
      }),
  },
  {
    name: 'exa_contents',
    category: 'research',
    url: 'https://exa.mpp.tempo.xyz/contents',
    method: 'POST',
    contentType: 'application/json',
    buildBody: (context) =>
      JSON.stringify({
        urls: context.urls.length > 0 ? context.urls : [pick(EXTRACT_URLS)],
        text: {
          maxCharacters: 1200,
        },
      }),
  },
  {
    name: 'exa_answer',
    category: 'research',
    url: 'https://exa.mpp.tempo.xyz/answer',
    method: 'POST',
    contentType: 'application/json',
    buildBody: (context) =>
      JSON.stringify({
        query: context.query || pick(RESEARCH_QUERIES),
        text: true,
      }),
  },
  {
    name: 'parallel_search',
    category: 'research',
    url: 'https://parallelmpp.dev/api/search',
    method: 'POST',
    contentType: 'application/json',
    buildBody: (context) =>
      JSON.stringify({ query: context.query || pick(RESEARCH_QUERIES), mode: 'fast' }),
  },
  {
    name: 'codex_wallet_stats',
    category: 'research',
    url: 'https://graph.codex.io/graphql',
    method: 'POST',
    contentType: 'application/json',
    buildBody: () =>
      JSON.stringify({
        query: `query WalletOverview {
  detailedWalletStats(input: {
    walletAddress: "${getTargetWalletAddress()}",
    includeNetworkBreakdown: true
  }) {
    walletAddress
    lastTransactionAt
    statsDay30 {
      statsUsd {
        realizedProfitUsd
        realizedProfitPercentage
        volumeUsd
      }
      statsNonCurrency {
        swaps
        wins
        losses
        uniqueTokens
      }
    }
    statsDay1 {
      statsUsd {
        realizedProfitUsd
        volumeUsd
      }
      statsNonCurrency {
        swaps
      }
    }
    networkBreakdown {
      networkId
      nativeTokenBalance
    }
  }
}`,
      }),
  },
  {
    name: 'parallel_extract',
    category: 'research',
    url: 'https://parallelmpp.dev/api/extract',
    method: 'POST',
    contentType: 'application/json',
    buildBody: (context) =>
      JSON.stringify({
        urls: context.urls.length > 0 ? context.urls : [pick(EXTRACT_URLS)],
        objective: context.objective || 'Summarize key information',
      }),
  },
  {
    name: 'browserbase_search',
    category: 'research',
    url: 'https://mpp.browserbase.com/search',
    method: 'POST',
    contentType: 'application/json',
    buildBody: (context) =>
      JSON.stringify({
        query: context.query || pick(RESEARCH_QUERIES),
        numResults: 5,
      }),
  },
  {
    name: 'browserbase_fetch',
    category: 'research',
    url: 'https://mpp.browserbase.com/fetch',
    method: 'POST',
    contentType: 'application/json',
    buildBody: (context) =>
      JSON.stringify({
        url: context.urls[0] || pick(FETCH_URLS),
        allowRedirects: true,
      }),
  },
  {
    name: 'openai_embeddings',
    category: 'research',
    url: 'https://openai.mpp.tempo.xyz/v1/embeddings',
    method: 'POST',
    contentType: 'application/json',
    buildBody: (context) =>
      JSON.stringify({
        input: context.input || pick(EMBEDDING_INPUTS),
        model: 'text-embedding-3-small',
        encoding_format: 'float',
      }),
  },
  {
    name: 'perplexity_embed',
    category: 'research',
    url: 'https://perplexity.mpp.paywithlocus.com/perplexity/embed',
    method: 'POST',
    contentType: 'application/json',
    buildBody: (context) =>
      JSON.stringify({
        input: context.input || pick(EMBEDDING_INPUTS),
        model: 'pplx-embed-v1-0.6b',
      }),
  },
  {
    name: 'perplexity_search',
    category: 'research',
    url: 'https://perplexity.mpp.paywithlocus.com/perplexity/search',
    method: 'POST',
    contentType: 'application/json',
    buildBody: (context) =>
      JSON.stringify({
        query: context.query || pick(RESEARCH_QUERIES),
        max_results: 5,
        max_tokens_per_page: 1024,
      }),
  },
  {
    name: 'fal_flux_schnell',
    category: 'creative',
    url: 'https://fal.mpp.tempo.xyz/fal-ai/flux/schnell',
    method: 'POST',
    contentType: 'application/json',
    buildBody: (context) =>
      JSON.stringify({
        prompt: context.imagePrompt || pick(CREATIVE_PROMPTS),
        num_images: 1,
        image_size: 'square',
      }),
  },
  {
    name: 'stableemail_send',
    category: 'email',
    url: 'https://stableemail.dev/api/send',
    method: 'POST',
    contentType: 'application/json',
    buildBody: (context) =>
      JSON.stringify({
        to: context.emailTo.length > 0 ? context.emailTo : ['agent@stableemail.dev'],
        subject: context.emailSubject || pick(EMAIL_SUBJECTS),
        text:
          context.emailText ||
          `Sent via Tempo MPP at ${new Date().toISOString()}. Testing machine payments protocol integration.`,
      }),
  },
  {
    name: 'stabletravel_flights',
    category: 'travel',
    url: 'https://stabletravel.dev/api/flights/search',
    method: 'POST',
    contentType: 'application/json',
    buildBody: (context) => {
      const flight =
        context.travelOrigin && context.travelDestination && context.travelDate
          ? {
              origin: context.travelOrigin,
              destination: context.travelDestination,
              date: context.travelDate,
            }
          : pick(TRAVEL_FLIGHTS)
      return JSON.stringify({
        originDestinations: [
          {
            id: '1',
            originLocationCode: flight.origin,
            destinationLocationCode: flight.destination,
            departureDateTimeRange: { date: flight.date, time: '10:00:00' },
          },
        ],
        travelers: [{ id: '1', travelerType: 'ADULT' }],
        sources: ['GDS'],
        searchCriteria: { maxFlightOffers: 3 },
      })
    },
  },
  {
    name: 'stableenrich_search',
    category: 'shopping',
    url: 'https://stableenrich.dev/api/apollo/people-search',
    method: 'POST',
    contentType: 'application/json',
    buildBody: (context) =>
      JSON.stringify({
        q_keywords: context.shoppingQuery || pick(SHOPPING_QUERIES),
        page: 1,
        per_page: 5,
      }),
  },
]

function parseChallenge(header) {
  const params = {}
  const regex = /(\w+)="((?:[^"\\]|\\.)*)"/g
  let match
  while ((match = regex.exec(header)) !== null) {
    params[match[1]] = match[2]
  }
  if (!params.id || !params.request) throw new Error('Invalid WWW-Authenticate challenge')

  const request = JSON.parse(Buffer.from(params.request, 'base64url').toString())
  return {
    id: params.id,
    realm: params.realm || '',
    method: params.method || 'tempo',
    intent: params.intent || 'charge',
    expires: params.expires,
    request,
    rawRequest: params.request,
  }
}

function buildCredential(challenge, txHash, walletAddress) {
  const wire = {
    challenge: {
      id: challenge.id,
      realm: challenge.realm,
      method: challenge.method,
      intent: challenge.intent,
      ...(challenge.expires ? { expires: challenge.expires } : {}),
      request: challenge.rawRequest,
    },
    payload: { hash: txHash, type: 'hash' },
    source: `did:pkh:eip155:${CHAIN_ID}:${walletAddress}`,
  }
  return `Payment ${Buffer.from(JSON.stringify(wire)).toString('base64url')}`
}

async function mppRequest(service, body, authHeader) {
  const headers = {
    'Content-Type': service.contentType,
    'User-Agent': 'tempo-bot/2.0',
  }
  if (authHeader) headers.Authorization = authHeader

  return fetch(service.url, {
    method: service.method,
    headers,
    body,
  })
}

function pickService({ category, serviceIndex, serviceName }) {
  const allowedCategories = getAllowedCategories()
  const allowedServices = getAllowedServices()

  let pool = MPP_SERVICES
  if (category) pool = pool.filter((service) => service.category === category)
  if (allowedCategories.length > 0) {
    pool = pool.filter((service) => allowedCategories.includes(service.category))
  }
  if (allowedServices.length > 0) {
    pool = pool.filter((service) => allowedServices.includes(service.name.toLowerCase()))
  }

  if (pool.length === 0) {
    throw new Error('No MPP services left after applying category/service filters')
  }

  if (serviceName) {
    const normalized = String(serviceName).trim().toLowerCase()
    const exact = pool.find((service) => service.name.toLowerCase() === normalized)
    if (!exact) {
      throw new Error(`Unknown --service-name '${serviceName}' after filters`)
    }
    return exact
  }

  if (serviceIndex !== undefined) {
    const parsed = Number.parseInt(serviceIndex, 10)
    if (!Number.isFinite(parsed) || parsed < 0) {
      throw new Error(`Invalid --service index '${serviceIndex}'`)
    }
    return pool[parsed % pool.length]
  }

  return pick(pool)
}

function decodeChallengeRequest(challenge) {
  const { amount, currency, recipient, methodDetails } = challenge.request
  if (!amount || !currency || !recipient) {
    throw new Error('Invalid payment request in challenge')
  }

  const normalizedCurrency = normalizeAddress(currency, 'MPP challenge currency')
  const token = TOKENS_BY_ADDRESS[normalizedCurrency]
  const amountRaw = BigInt(amount)
  if (amountRaw <= 0n) throw new Error(`MPP challenge amount must be positive, got ${amountRaw}`)

  return {
    amountRaw,
    currency: normalizedCurrency,
    recipient: normalizeAddress(recipient, 'MPP challenge recipient'),
    memo:
      methodDetails?.memo && /^0x[0-9a-fA-F]{64}$/.test(String(methodDetails.memo).trim())
        ? String(methodDetails.memo).trim()
        : undefined,
    token:
      token ||
      {
        name: normalizedCurrency,
        address: normalizedCurrency,
        decimals: 6,
      },
    recognizedCurrency: Boolean(token),
  }
}

function validateChallengeRequest(challenge) {
  const payment = decodeChallengeRequest(challenge)
  if (!payment.recognizedCurrency) {
    throw new Error(`MPP challenge requested unsupported currency ${payment.currency}`)
  }
  const allowedCurrencies = getAllowedCurrencies()
  if (!allowedCurrencies.has(payment.currency)) {
    throw new Error(`MPP challenge currency ${payment.token.name} is not in TEMPO_MPP_ALLOWED_CURRENCIES`)
  }

  const maxChargeRaw = getMaxChargeRaw()
  if (payment.amountRaw > maxChargeRaw) {
    throw new Error(
      `MPP challenge amount ${formatUnits(payment.amountRaw, payment.token.decimals)} ${payment.token.name} exceeds TEMPO_MPP_MAX_CHARGE=${formatUnits(maxChargeRaw, payment.token.decimals)}`,
    )
  }

  return payment
}

async function quoteMppPayment({ serviceIndex, serviceName, category }) {
  const service = pickService({ category, serviceIndex, serviceName })
  const body = service.buildBody(getRequestContext())

  const response = await mppRequest(service, body)
  if (response.status !== 402) {
    const text = await response.text()
    throw new Error(`Expected 402, got ${response.status}: ${text.slice(0, 200)}`)
  }

  const wwwAuthenticate = response.headers.get('www-authenticate')
  if (!wwwAuthenticate) throw new Error('No WWW-Authenticate header in 402 response')

  const challenge = parseChallenge(wwwAuthenticate)
  const payment = decodeChallengeRequest(challenge)
  const maxChargeRaw = getMaxChargeRaw()
  const allowedCurrencies = getAllowedCurrencies()

  return {
    action: 'mpp_quote',
    service: service.name,
    serviceUrl: service.url,
    category: service.category,
    amountQuoted: formatUnits(payment.amountRaw, payment.token.decimals),
    amountQuotedRaw: payment.amountRaw.toString(),
    currency: payment.token.name,
    currencyAddress: payment.token.address,
    recipient: payment.recipient,
    challengeId: challenge.id,
    intent: challenge.intent,
    method: challenge.method,
    recognizedCurrency: payment.recognizedCurrency,
    withinAllowedCurrencies: allowedCurrencies.has(payment.currency),
    withinMaxCharge: payment.amountRaw <= maxChargeRaw,
    maxCharge: formatUnits(maxChargeRaw, payment.token.decimals),
  }
}

async function executeMppPayment({ walletProfile, serviceIndex, serviceName, category }) {
  const { wallet, client } = createTempoClientForProfile(walletProfile)
  const service = pickService({ category, serviceIndex, serviceName })
  const body = service.buildBody(getRequestContext())

  const response1 = await mppRequest(service, body)
  if (response1.status !== 402) {
    const text = await response1.text()
    throw new Error(`Expected 402, got ${response1.status}: ${text.slice(0, 200)}`)
  }

  const wwwAuthenticate = response1.headers.get('www-authenticate')
  if (!wwwAuthenticate) throw new Error('No WWW-Authenticate header in 402 response')

  const challenge = parseChallenge(wwwAuthenticate)
  if (challenge.intent !== 'charge') {
    throw new Error(
      `MPP service '${service.name}' requires unsupported intent='${challenge.intent}'. This client currently supports charge-only flows.`,
    )
  }
  const payment = validateChallengeRequest(challenge)

  const transferParameters = {
    amount: payment.amountRaw,
    feeToken: payment.token.address,
    to: payment.recipient,
    token: payment.token.address,
    ...(payment.memo ? { memo: payment.memo } : {}),
  }

  appendDebugLog({
    event: 'mpp_challenge_received',
    service: service.name,
    serviceUrl: service.url,
    category: service.category,
    wallet: wallet.profile,
    challengeId: challenge.id,
    challengeMethod: challenge.method,
    challengeIntent: challenge.intent,
    recipient: payment.recipient,
    amountRaw: payment.amountRaw.toString(),
    currency: payment.token.name,
    memo: payment.memo || null,
  })

  const result = await client.token.transferSync(transferParameters)
  const txHash = result.receipt.transactionHash

  const authHeader = buildCredential(challenge, txHash, wallet.accountAddress)
  const response2 = await mppRequest(service, body, authHeader)
  if (!response2.ok) {
    const text = await response2.text()
    appendDebugLog({
      event: 'mpp_payment_failed',
      service: service.name,
      serviceUrl: service.url,
      category: service.category,
      wallet: wallet.profile,
      challengeId: challenge.id,
      txHash,
      recipient: payment.recipient,
      amountRaw: payment.amountRaw.toString(),
      currency: payment.token.name,
      memo: payment.memo || null,
      responseStatus: response2.status,
      responseBody: text.slice(0, 500),
    })
    throw new Error(`MPP service returned ${response2.status}: ${text.slice(0, 200)}`)
  }

  const resultText = await response2.text()
  let resultData
  try {
    resultData = JSON.parse(resultText)
  } catch {
    resultData = { raw: resultText.slice(0, 500) }
  }

  appendDebugLog({
    event: 'mpp_payment_succeeded',
    service: service.name,
    serviceUrl: service.url,
    category: service.category,
    wallet: wallet.profile,
    challengeId: challenge.id,
    txHash,
    recipient: payment.recipient,
    amountRaw: payment.amountRaw.toString(),
    currency: payment.token.name,
    memo: payment.memo || null,
    resultSummary: JSON.stringify(resultData).slice(0, 500),
  })

  return {
    action: 'mpp_payment',
    service: service.name,
    serviceUrl: service.url,
    category: service.category,
    wallet: wallet.profile,
    walletAddress: wallet.accountAddress,
    signerMode: wallet.signingMode,
    signerAddress: wallet.derivedSignerAddress,
    accessKeyAddress: wallet.accessKeyAddress,
    amountPaid: formatUnits(payment.amountRaw, payment.token.decimals),
    amountPaidRaw: payment.amountRaw.toString(),
    currency: payment.token.name,
    currencyAddress: payment.token.address,
    recipient: payment.recipient,
    txHash,
    explorerUrl: `${EXPLORER_URL}/tx/${txHash}`,
    resultSummary: JSON.stringify(resultData).slice(0, 600),
  }
}

async function main() {
  loadDotenv()
  const warnings = getConfigWarnings()
  const args = process.argv.slice(2)
  const command = args[0]

  function getOpt(flag) {
    const index = args.indexOf(flag)
    return index >= 0 ? args[index + 1] : undefined
  }

  if (command === 'pay') {
    const walletProfile = getOpt('--wallet') || getDefaultWalletName({ requireSigner: true })
    const serviceIndex = getOpt('--service')
    const serviceName = getOpt('--service-name')
    const category = getOpt('--category')?.toLowerCase()
    const result = await executeMppPayment({ walletProfile, serviceIndex, serviceName, category })
    console.log(serialize({ warnings, ...result }))
    return
  }

  if (command === 'quote') {
    const serviceIndex = getOpt('--service')
    const serviceName = getOpt('--service-name')
    const category = getOpt('--category')?.toLowerCase()
    const result = await quoteMppPayment({ serviceIndex, serviceName, category })
    console.log(serialize({ warnings, ...result }))
    return
  }

  if (command === 'list-services') {
    const allowedCategories = getAllowedCategories()
    const allowedServices = getAllowedServices()
    console.log(
      serialize({
        warnings,
        maxCharge: formatUnits(getMaxChargeRaw(), 6),
        services: MPP_SERVICES.map((service, index) => ({
          index,
          name: service.name,
          category: service.category,
          url: service.url,
          allowedByCategory:
            allowedCategories.length === 0 || allowedCategories.includes(service.category),
          allowedByName:
            allowedServices.length === 0 ||
            allowedServices.includes(service.name.toLowerCase()),
        })),
      }),
    )
    return
  }

  fatal(
    `unknown command '${command}'. use: pay --wallet <profile> [--category research|creative|email|travel|shopping] [--service-name <name>] | quote [--category <category>] [--service-name <name>] | list-services`,
  )
}

main().catch((error) => {
  fatal(error instanceof Error ? error.message : String(error))
})
