import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { CoachRules } from '../api/types'
import { appLanguage, copyText } from '../lib/clipboard'
import { errorText } from '../lib/errors'

/** Mục `mcpServers` cho claude_desktop_config.json (tên khóa theo docs: "chess-coach"). */
export function mcpConfigSnippet(rules: CoachRules): string {
  return JSON.stringify({ mcpServers: { 'chess-coach': rules.mcp_server } }, null, 2)
}

/** Cài đặt > Kết nối Claude Desktop: cấu hình MCP và nút “Chép hướng dẫn Project” (GET /api/coach/rules). */
export function ClaudeSetup({ language }: { language: string }) {
  const { t } = useTranslation()
  const [rules, setRules] = useState<CoachRules | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [status, setStatus] = useState<{ what: 'config' | 'instructions'; ok: boolean } | null>(null)

  useEffect(() => {
    api.coachRules(appLanguage(language)).then(setRules, (e: unknown) => setError(errorText(t, e)))
  }, [language, t])

  const [extension, setExtension] = useState<{ path: string; opened: boolean } | null>(null)

  if (error) return <p className="error">{error}</p>
  if (!rules) return null

  const config = mcpConfigSnippet(rules)
  const copy = async (what: 'config' | 'instructions', text: string) =>
    setStatus({ what, ok: await copyText(text) })

  const install = () =>
    api.installClaudeExtension().then(setExtension, (e: unknown) => setError(errorText(t, e)))

  return (
    <section className="claude-setup">
      <h3>{t('claude.title')}</h3>
      <p>{t('claude.intro')}</p>
      <p>
        <button className="primary" onClick={() => void install()}>
          {t('claude.extension')}
        </button>
      </p>
      <p className="muted small">{t('claude.extensionHint')}</p>
      {extension && (
        <p className="notice">
          {extension.opened ? t('claude.extensionOpened') : t('claude.extensionManual', { path: extension.path })}
        </p>
      )}
      <h4>{t('claude.manual')}</h4>
      <ol>
        <li>
          <p>{t('claude.step1')}</p>
          <pre>{config}</pre>
          <button onClick={() => void copy('config', config)}>{t('claude.copyConfig')}</button>
        </li>
        <li>
          <p>{t('claude.step2')}</p>
          <button className="primary" onClick={() => void copy('instructions', rules.project_instructions)}>
            {t('claude.copyInstructions')}
          </button>{' '}
          <span className="muted">{t('claude.rulesVersion', { version: rules.rules_version })}</span>
        </li>
      </ol>
      {status?.ok && <p className="notice">{t('claude.copied')}</p>}
      {status && !status.ok && (
        <>
          <p className="error">{t('claude.copyFailed')}</p>
          <textarea readOnly rows={8} value={status.what === 'config' ? config : rules.project_instructions} />
        </>
      )}
    </section>
  )
}
