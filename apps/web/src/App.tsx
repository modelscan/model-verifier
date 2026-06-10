import { useEffect, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Github, LayoutDashboard, LogIn } from 'lucide-react'

import {
  getMe,
  getModels,
  requestEmailLoginCode,
  verifyEmailLoginCode,
} from './api/client'
import { ModelVerificationPage } from './components/ModelVerificationPage'
import type { Principal } from './api/client'
import { useI18n } from './i18n/I18nProvider'
import { verifyApiPath, verifyPath } from './paths'

const anonymousPrincipal: Principal = {
  authenticated: false,
  kind: null,
  user: null,
}

function loginWithGithub(nextPath = '/') {
  window.location.href = verifyApiPath(`/api/auth/github?next=${encodeURIComponent(nextPath)}`)
}

function loginWithGoogle(nextPath = '/') {
  window.location.href = verifyApiPath(`/api/auth/google?next=${encodeURIComponent(nextPath)}`)
}

function EmailLoginForm({ nextPath = '/' }: { nextPath?: string }) {
  const { messages } = useI18n()
  const [email, setEmail] = useState('')
  const [code, setCode] = useState('')
  const [sent, setSent] = useState(false)
  const [message, setMessage] = useState<{ tone: 'success' | 'error'; text: string } | null>(null)

  const requestCode = useMutation({
    mutationFn: () => requestEmailLoginCode(email),
    onMutate: () => setMessage(null),
    onSuccess: () => {
      setSent(true)
      setMessage({ tone: 'success', text: messages.home.emailCodeSent })
    },
    onError: (err: Error) => setMessage({ tone: 'error', text: err.message }),
  })

  const verifyCode = useMutation({
    mutationFn: () => verifyEmailLoginCode(email, code),
    onMutate: () => setMessage(null),
    onSuccess: () => {
      window.location.href = nextPath
    },
    onError: (err: Error) => setMessage({ tone: 'error', text: err.message }),
  })

  return (
    <div className="emailLoginForm">
      <input
        disabled={requestCode.isPending || verifyCode.isPending || sent}
        inputMode="email"
        placeholder={messages.home.emailPlaceholder}
        type="email"
        value={email}
        onChange={(event) => setEmail(event.target.value)}
      />
      <div className="emailLoginCodeField">
        <input
          className="emailLoginCodeInput"
          disabled={verifyCode.isPending}
          inputMode="numeric"
          maxLength={6}
          placeholder={messages.home.emailCodePlaceholder}
          value={code}
          onChange={(event) => setCode(event.target.value.replace(/\D/g, '').slice(0, 6))}
        />
        <button
          className="secondary emailLoginInlineSendButton"
          type="button"
          disabled={!email.trim() || requestCode.isPending || verifyCode.isPending}
          onClick={() => requestCode.mutate()}
        >
          {requestCode.isPending ? '发送中' : messages.home.sendEmailCode}
        </button>
      </div>
      <button className="primary emailLoginAction" type="button" disabled={code.length !== 6 || verifyCode.isPending} onClick={() => verifyCode.mutate()}>
        {messages.home.login}
      </button>
      {message && <div className={message.tone === 'error' ? 'inlineNotice errorNotice' : 'inlineNotice successNotice'}>{message.text}</div>}
    </div>
  )
}

function LoginDropdown({ nextPath }: { nextPath: string }) {
  const { messages } = useI18n()
  return (
    <div className="homeLoginDropdown" role="menu" aria-label={messages.home.loginMethods}>
      <div className="homeLoginSection">
        <div className="homeLoginSectionTitle">{messages.home.socialLogin}</div>
        <button className="homeLoginProviderButton" type="button" role="menuitem" onClick={() => loginWithGithub(nextPath)}>
          <Github size={17} />
          {messages.home.githubLogin}
        </button>
        <button className="homeLoginProviderButton" type="button" role="menuitem" onClick={() => loginWithGoogle(nextPath)}>
          <LogIn size={17} />
          {messages.home.googleLogin}
        </button>
      </div>
      <div className="homeLoginDivider" aria-hidden="true" />
      <div className="homeLoginSection">
        <div className="homeLoginSectionTitle">{messages.home.emailCodeLogin}</div>
        <EmailLoginForm nextPath={nextPath} />
      </div>
    </div>
  )
}

function AuthNavAction({ me }: { me: Principal }) {
  const { messages } = useI18n()
  const [showLoginDropdown, setShowLoginDropdown] = useState(false)
  const isAuthenticatedUser = me.authenticated && me.kind === 'user'

  useEffect(() => {
    if (!showLoginDropdown) return undefined
    const closeDropdown = () => setShowLoginDropdown(false)
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') closeDropdown()
    }
    window.addEventListener('click', closeDropdown)
    window.addEventListener('keydown', closeOnEscape)
    return () => {
      window.removeEventListener('click', closeDropdown)
      window.removeEventListener('keydown', closeOnEscape)
    }
  }, [showLoginDropdown])

  return isAuthenticatedUser ? (
    <button
      className="secondary homeLoginButton modelVerificationConsoleButton"
      onClick={() => {
        window.location.href = '/app'
      }}
      type="button"
      aria-label={messages.home.enterConsole}
      title={messages.home.enterConsole}
    >
      <LayoutDashboard size={16} />
      <span>{messages.home.enterConsole}</span>
    </button>
  ) : (
    <>
      <button
        className="secondary homeLoginButton modelVerificationConsoleButton"
        onClick={() => setShowLoginDropdown((open) => !open)}
        type="button"
        aria-expanded={showLoginDropdown}
        aria-haspopup="menu"
        aria-label={messages.home.login}
        title={messages.home.login}
      >
        <LogIn size={16} />
        <span>{messages.home.login}</span>
      </button>
      {showLoginDropdown && <LoginDropdown nextPath={verifyPath('/')} />}
    </>
  )
}

export function App() {
  const me = useQuery({ queryKey: ['me', 'user'], queryFn: () => getMe('user') })
  const principal = me.data || anonymousPrincipal
  const verificationModels = useQuery({
    queryKey: ['models', 'verification-page'],
    queryFn: getModels,
    enabled: Boolean(me.data?.authenticated && me.data.kind === 'user'),
  })

  return (
    <ModelVerificationPage
      me={principal}
      models={verificationModels.data?.items || []}
      renderAuthAction={() => <AuthNavAction me={principal} />}
    />
  )
}
