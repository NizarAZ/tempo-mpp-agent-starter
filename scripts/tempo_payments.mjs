import process from 'node:process'
import { parseUnits } from 'viem'
import {
  EXPLORER_URL,
  createTempoClientForProfile,
  fatal,
  getAddressWalletProfiles,
  getConfigWarnings,
  getDefaultWalletName,
  getSigningWalletProfiles,
  getWalletAddress,
  getWalletProfile,
  loadDotenv,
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
  'eurc.e': {
    name: 'EURC.e',
    address: '0x20c0000000000000000000001621e21f71cf12fb',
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

function getToken(token) {
  const key = String(token || '').trim().toLowerCase()
  const value = TOKENS[key]
  if (!value) {
    fatal(
      `unknown token '${token}'. valid tokens: ${Object.values(TOKENS)
        .map((item) => item.name)
        .sort()
        .join(', ')}`,
    )
  }
  return value
}

function parseTokenList(rawValue) {
  if (!rawValue?.trim()) return Object.values(TOKENS)

  const deduped = []
  for (const item of rawValue.split(',')) {
    const token = getToken(item)
    if (!deduped.some((existing) => existing.address === token.address)) {
      deduped.push(token)
    }
  }
  return deduped
}

function formatUnits(value, decimals) {
  const divisor = 10n ** BigInt(decimals)
  const whole = value / divisor
  const fraction = value % divisor
  if (fraction === 0n) return whole.toString()
  return `${whole}.${fraction.toString().padStart(decimals, '0').replace(/0+$/, '')}`
}

function parseBps(value, label) {
  const parsed = Number.parseInt(String(value), 10)
  if (!Number.isFinite(parsed) || parsed < 0 || parsed > 10_000) {
    fatal(`invalid ${label}: ${value}`)
  }
  return parsed
}

function serialize(value) {
  return JSON.stringify(
    value,
    (_, item) => (typeof item === 'bigint' ? item.toString() : item),
    2,
  )
}

function normalizeErrorMessage(error) {
  const message =
    error?.shortMessage ||
    error?.details ||
    error?.message ||
    String(error)
  return message.replace(/\s+/g, ' ').trim()
}

function getRecipientAddress(parameters) {
  if (parameters.toAddress?.trim()) return parameters.toAddress.trim()
  if (!parameters.toWallet) fatal('provide --to-wallet or --to-address')
  return getWalletAddress(parameters.toWallet)
}

function profileSummary(profileName) {
  const profile = getWalletProfile(profileName)
  return {
    wallet: profile.profile,
    label: profile.label,
    address: profile.address,
    signingMode: profile.signingMode,
    canSign: profile.canSign,
    signerAddress: profile.derivedSignerAddress,
    accessKeyAddress: profile.accessKeyAddress,
  }
}

async function setFeeToken(parameters) {
  const token = getToken(parameters.token)
  const { wallet, client } = createTempoClientForProfile(parameters.wallet)
  const result = await client.fee.setUserTokenSync({ token: token.address })
  return {
    action: 'set_fee_token',
    wallet: wallet.profile,
    walletAddress: wallet.accountAddress,
    signerMode: wallet.signingMode,
    signerAddress: wallet.derivedSignerAddress,
    accessKeyAddress: wallet.accessKeyAddress,
    token: token.name,
    tokenAddress: token.address,
    txHash: result.receipt.transactionHash,
    explorerUrl: `${EXPLORER_URL}/tx/${result.receipt.transactionHash}`,
    result,
  }
}

async function sendPayment(parameters) {
  const { wallet, client } = createTempoClientForProfile(parameters.fromWallet)
  const token = getToken(parameters.token)
  const feeToken = getToken(parameters.feeToken)
  const recipient = getRecipientAddress(parameters)

  const result = await client.token.transferSync({
    amount: parseUnits(parameters.amount, token.decimals),
    feeToken: feeToken.address,
    to: recipient,
    token: token.address,
  })

  return {
    action: 'send_payment',
    fromWallet: wallet.profile,
    fromAddress: wallet.accountAddress,
    fromSignerMode: wallet.signingMode,
    fromSignerAddress: wallet.derivedSignerAddress,
    accessKeyAddress: wallet.accessKeyAddress,
    toWallet: parameters.toWallet || null,
    toAddress: recipient,
    token: token.name,
    tokenAddress: token.address,
    feeToken: feeToken.name,
    feeTokenAddress: feeToken.address,
    amount: parameters.amount,
    amountRaw: result.amount,
    txHash: result.receipt.transactionHash,
    explorerUrl: `${EXPLORER_URL}/tx/${result.receipt.transactionHash}`,
    result,
  }
}

async function getSellQuote(parameters) {
  const { wallet, client } = createTempoClientForProfile(parameters.wallet)
  const tokenIn = getToken(parameters.tokenIn)
  const tokenOut = getToken(parameters.tokenOut)
  const amountIn = parseUnits(parameters.amount, tokenIn.decimals)
  const quote = await client.dex.getSellQuote({
    tokenIn: tokenIn.address,
    tokenOut: tokenOut.address,
    amountIn,
  })

  return {
    action: 'get_sell_quote',
    wallet: wallet.profile,
    walletAddress: wallet.accountAddress,
    signerMode: wallet.signingMode,
    signerAddress: wallet.derivedSignerAddress,
    accessKeyAddress: wallet.accessKeyAddress,
    tokenIn: tokenIn.name,
    tokenInAddress: tokenIn.address,
    tokenOut: tokenOut.name,
    tokenOutAddress: tokenOut.address,
    amountIn: parameters.amount,
    amountInRaw: amountIn.toString(),
    quoteAmountOut: formatUnits(quote, tokenOut.decimals),
    quoteAmountOutRaw: quote.toString(),
  }
}

async function swapSell(parameters) {
  const { wallet, client } = createTempoClientForProfile(parameters.wallet)
  const tokenIn = getToken(parameters.tokenIn)
  const tokenOut = getToken(parameters.tokenOut)
  const feeToken = getToken(parameters.feeToken)
  const slippageBps = parseBps(parameters.slippageBps ?? '50', 'slippage-bps')
  const amountIn = parseUnits(parameters.amount, tokenIn.decimals)

  const quotedAmountOut = await client.dex.getSellQuote({
    tokenIn: tokenIn.address,
    tokenOut: tokenOut.address,
    amountIn,
  })
  const minAmountOut = (quotedAmountOut * BigInt(10_000 - slippageBps)) / 10_000n

  const balanceInBefore = await client.token.getBalance({ token: tokenIn.address })
  const balanceOutBefore = await client.token.getBalance({ token: tokenOut.address })
  const feeBalanceBefore =
    feeToken.address === tokenIn.address
      ? balanceInBefore
      : feeToken.address === tokenOut.address
        ? balanceOutBefore
        : await client.token.getBalance({ token: feeToken.address })

  const approval = await client.token.approveSync({
    amount: amountIn,
    spender: '0xdec0000000000000000000000000000000000000',
    token: tokenIn.address,
    feeToken: feeToken.address,
  })

  const swap = await client.dex.sellSync({
    amountIn,
    minAmountOut,
    tokenIn: tokenIn.address,
    tokenOut: tokenOut.address,
    feeToken: feeToken.address,
  })

  const balanceInAfter = await client.token.getBalance({ token: tokenIn.address })
  const balanceOutAfter = await client.token.getBalance({ token: tokenOut.address })
  const feeBalanceAfter =
    feeToken.address === tokenIn.address
      ? balanceInAfter
      : feeToken.address === tokenOut.address
        ? balanceOutAfter
        : await client.token.getBalance({ token: feeToken.address })

  return {
    action: 'swap_sell',
    wallet: wallet.profile,
    walletAddress: wallet.accountAddress,
    signerMode: wallet.signingMode,
    signerAddress: wallet.derivedSignerAddress,
    accessKeyAddress: wallet.accessKeyAddress,
    tokenIn: tokenIn.name,
    tokenInAddress: tokenIn.address,
    tokenOut: tokenOut.name,
    tokenOutAddress: tokenOut.address,
    feeToken: feeToken.name,
    feeTokenAddress: feeToken.address,
    amountIn: parameters.amount,
    amountInRaw: amountIn.toString(),
    quotedAmountOut: formatUnits(quotedAmountOut, tokenOut.decimals),
    quotedAmountOutRaw: quotedAmountOut.toString(),
    minAmountOut: formatUnits(minAmountOut, tokenOut.decimals),
    minAmountOutRaw: minAmountOut.toString(),
    slippageBps,
    approvalTxHash: approval.receipt.transactionHash,
    approvalExplorerUrl: `${EXPLORER_URL}/tx/${approval.receipt.transactionHash}`,
    swapTxHash: swap.receipt.transactionHash,
    swapExplorerUrl: `${EXPLORER_URL}/tx/${swap.receipt.transactionHash}`,
    balanceDeltas: {
      tokenIn: {
        before: formatUnits(balanceInBefore, tokenIn.decimals),
        after: formatUnits(balanceInAfter, tokenIn.decimals),
        delta: formatUnits(balanceInAfter - balanceInBefore, tokenIn.decimals),
      },
      tokenOut: {
        before: formatUnits(balanceOutBefore, tokenOut.decimals),
        after: formatUnits(balanceOutAfter, tokenOut.decimals),
        delta: formatUnits(balanceOutAfter - balanceOutBefore, tokenOut.decimals),
      },
      feeToken: {
        before: formatUnits(feeBalanceBefore, feeToken.decimals),
        after: formatUnits(feeBalanceAfter, feeToken.decimals),
        delta: formatUnits(feeBalanceAfter - feeBalanceBefore, feeToken.decimals),
      },
    },
    approval,
    swap,
  }
}

async function scanDexRoutes(parameters) {
  const { wallet, client } = createTempoClientForProfile(parameters.wallet)
  const selectedTokens = parseTokenList(parameters.tokens)
  const routes = []

  for (const tokenIn of selectedTokens) {
    const amountIn = parseUnits(parameters.amount, tokenIn.decimals)
    for (const tokenOut of selectedTokens) {
      if (tokenIn.address === tokenOut.address) continue

      try {
        const quote = await client.dex.getSellQuote({
          tokenIn: tokenIn.address,
          tokenOut: tokenOut.address,
          amountIn,
        })
        routes.push({
          tokenIn: tokenIn.name,
          tokenOut: tokenOut.name,
          amountIn: parameters.amount,
          amountInRaw: amountIn.toString(),
          status: 'quotable',
          quoteAmountOut: formatUnits(quote, tokenOut.decimals),
          quoteAmountOutRaw: quote.toString(),
        })
      } catch (error) {
        routes.push({
          tokenIn: tokenIn.name,
          tokenOut: tokenOut.name,
          amountIn: parameters.amount,
          amountInRaw: amountIn.toString(),
          status: 'unavailable',
          error: normalizeErrorMessage(error),
        })
      }
    }
  }

  return {
    action: 'scan_dex_routes',
    wallet: wallet.profile,
    walletAddress: wallet.accountAddress,
    signerMode: wallet.signingMode,
    signerAddress: wallet.derivedSignerAddress,
    accessKeyAddress: wallet.accessKeyAddress,
    amountIn: parameters.amount,
    tokens: selectedTokens.map((token) => token.name),
    quotableRoutes: routes.filter((route) => route.status === 'quotable').length,
    unavailableRoutes: routes.filter((route) => route.status === 'unavailable').length,
    routes,
  }
}

async function getUserFeeToken(parameters) {
  const { wallet, client } = createTempoClientForProfile(parameters.wallet)
  const feeToken = await client.fee.getUserToken({ account: wallet.accountAddress })
  const token = feeToken ? TOKENS_BY_ADDRESS[feeToken.address.toLowerCase()] : null

  return {
    action: 'get_user_fee_token',
    wallet: wallet.profile,
    walletAddress: wallet.accountAddress,
    signerMode: wallet.signingMode,
    signerAddress: wallet.derivedSignerAddress,
    accessKeyAddress: wallet.accessKeyAddress,
    token: token?.name || null,
    tokenAddress: feeToken?.address || null,
  }
}

async function accessKeyStatus(parameters) {
  const profile = getWalletProfile(parameters.wallet)
  const response = {
    action: 'access_key_status',
    wallet: profile.profile,
    walletAddress: profile.address,
    signerMode: profile.signingMode,
    canSign: profile.canSign,
    signerAddress: profile.derivedSignerAddress,
    accessKeyAddress: profile.accessKeyAddress,
  }

  if (!profile.canSign || profile.signingMode !== 'access_key') return response

  const { wallet, client } = createTempoClientForProfile(parameters.wallet)
  const feeToken = await client.fee.getUserToken({ account: wallet.accountAddress })
  response.userFeeToken =
    TOKENS_BY_ADDRESS[feeToken?.address?.toLowerCase()]?.name || feeToken?.address || null

  try {
    const metadata = await client.accessKey.getMetadata({
      account: wallet.accountAddress,
      accessKey: wallet.accessKeyAddress,
    })
    response.metadata = {
      address: metadata.address,
      keyType: metadata.keyType,
      expiry: metadata.expiry?.toString?.() ?? metadata.expiry ?? null,
      spendPolicy: metadata.spendPolicy,
      isRevoked: metadata.isRevoked,
    }

    if (metadata.spendPolicy === 'limited') {
      response.remainingLimits = {}
      for (const token of Object.values(TOKENS)) {
        try {
          const limit = await client.accessKey.getRemainingLimit({
            account: wallet.accountAddress,
            accessKey: wallet.accessKeyAddress,
            token: token.address,
          })
          response.remainingLimits[token.name] = formatUnits(limit, token.decimals)
        } catch (error) {
          response.remainingLimits[token.name] = `error: ${error.message}`
        }
      }
    }
  } catch (error) {
    response.metadataError = error instanceof Error ? error.message : String(error)
  }

  return response
}

function parseArgs(argv) {
  const [command, ...rest] = argv
  const options = { _: [] }
  for (let index = 0; index < rest.length; index += 1) {
    const item = rest[index]
    if (!item.startsWith('--')) {
      options._.push(item)
      continue
    }
    const key = item.slice(2)
    const value = rest[index + 1]
    if (!value || value.startsWith('--')) fatal(`missing value for --${key}`)
    options[key] = value
    index += 1
  }
  return { command, options }
}

async function main() {
  loadDotenv()
  const warnings = getConfigWarnings()
  const { command, options } = parseArgs(process.argv.slice(2))
  const signerProfiles = getSigningWalletProfiles()
  const addressProfiles = getAddressWalletProfiles()

  if (!command) fatal('missing command')

  if (command === 'list-profiles') {
    console.log(
      serialize({
        warnings,
        defaultWallet: getDefaultWalletName(),
        defaultSignerWallet: getDefaultWalletName({ requireSigner: true }),
        signerWallets: signerProfiles,
        addressWallets: addressProfiles,
        profiles: addressProfiles.map(profileSummary),
      }),
    )
    return
  }

  if (command === 'profile-info') {
    const wallet = options.wallet || getDefaultWalletName()
    console.log(serialize({ warnings, ...profileSummary(wallet) }))
    return
  }

  if (command === 'set-fee-token') {
    if (!options.wallet) fatal('missing --wallet')
    if (!options.token) fatal('missing --token')
    console.log(serialize(await setFeeToken(options)))
    return
  }

  if (command === 'send-payment') {
    if (!options['from-wallet']) fatal('missing --from-wallet')
    if (!options.token) fatal('missing --token')
    if (!options['fee-token']) fatal('missing --fee-token')
    if (!options.amount) fatal('missing --amount')
    if (!options['to-wallet'] && !options['to-address']) {
      fatal('provide --to-wallet or --to-address')
    }

    console.log(
      serialize(
        await sendPayment({
          amount: options.amount,
          feeToken: options['fee-token'],
          fromWallet: options['from-wallet'],
          toAddress: options['to-address'],
          toWallet: options['to-wallet'],
          token: options.token,
        }),
      ),
    )
    return
  }

  if (command === 'get-sell-quote') {
    if (!options.wallet) fatal('missing --wallet')
    if (!options['token-in']) fatal('missing --token-in')
    if (!options['token-out']) fatal('missing --token-out')
    if (!options.amount) fatal('missing --amount')

    console.log(
      serialize(
        await getSellQuote({
          amount: options.amount,
          tokenIn: options['token-in'],
          tokenOut: options['token-out'],
          wallet: options.wallet,
        }),
      ),
    )
    return
  }

  if (command === 'scan-dex-routes') {
    if (!options.wallet) fatal('missing --wallet')
    if (!options.amount) fatal('missing --amount')

    console.log(
      serialize(
        await scanDexRoutes({
          amount: options.amount,
          tokens: options.tokens,
          wallet: options.wallet,
        }),
      ),
    )
    return
  }

  if (command === 'swap-sell') {
    if (!options.wallet) fatal('missing --wallet')
    if (!options['token-in']) fatal('missing --token-in')
    if (!options['token-out']) fatal('missing --token-out')
    if (!options['fee-token']) fatal('missing --fee-token')
    if (!options.amount) fatal('missing --amount')

    console.log(
      serialize(
        await swapSell({
          amount: options.amount,
          feeToken: options['fee-token'],
          slippageBps: options['slippage-bps'],
          tokenIn: options['token-in'],
          tokenOut: options['token-out'],
          wallet: options.wallet,
        }),
      ),
    )
    return
  }

  if (command === 'get-user-fee-token') {
    const wallet = options.wallet || getDefaultWalletName({ requireSigner: true })
    console.log(serialize(await getUserFeeToken({ wallet })))
    return
  }

  if (command === 'access-key-status') {
    const wallet = options.wallet || getDefaultWalletName({ requireSigner: true })
    console.log(serialize(await accessKeyStatus({ wallet })))
    return
  }

  fatal(
    `unknown command '${command}'. use one of: list-profiles, profile-info, set-fee-token, send-payment, get-sell-quote, scan-dex-routes, swap-sell, get-user-fee-token, access-key-status`,
  )
}

main().catch((error) => {
  fatal(error instanceof Error ? error.message : String(error))
})
