import { Agentation } from 'agentation'

// Set VITE_FEEDBACK_URL to send annotations to a local receiver; without it Agentation copies them to the clipboard.
const url = import.meta.env.VITE_FEEDBACK_URL as string | undefined

async function send(output: string) {
  const res = await fetch(url!, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ output }) })
  if (!res.ok) throw new Error(`feedback receiver answered ${res.status}`)
}

export default function DevFeedback() {
  return <Agentation appName="docket web" onSubmit={url ? send : undefined} />
}
