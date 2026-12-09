import { useEffect, useState } from 'react'
import { protectedRequest } from '../services/auth.js'

export default function usePrivateRead(path) {
  const [state, setState] = useState({ path: null })
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    if (!path) return undefined
    let active = true
    protectedRequest(path).then(
      (data) => { if (active) setState({ path, data }) },
      (error) => { if (active) setState({ path, error }) },
    )
    return () => { active = false }
  }, [path, attempt])
  const retry = () => { setState({ path: null }); setAttempt((value) => value + 1) }
  return { ...(state.path === path ? state : { loading: Boolean(path) }), retry }
}
