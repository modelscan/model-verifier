import type { Messages } from './index'

export const en: Messages = {
  common: {
    appName: 'ModelScan',
    language: 'Language',
    chinese: '中文',
    english: 'English',
  },
  metadata: {
    title: 'ModelScan - Model Verification',
    description: 'ModelScan model verification runs black-box probes for OpenAI-compatible and Anthropic-compatible model gateways and produces protocol, usage, capability, and risk reports.',
  },
  home: {
    login: 'Log in',
    loginMethods: 'Login methods',
    socialLogin: 'Social accounts',
    emailCodeLogin: 'Email code',
    enterConsole: 'Open console',
    githubLogin: 'Continue with GitHub',
    googleLogin: 'Continue with Google',
    emailPlaceholder: 'Email',
    emailCodePlaceholder: '6-digit code',
    sendEmailCode: 'Send code',
    emailCodeSent: 'Verification code sent. Check your email.',
  },
}
