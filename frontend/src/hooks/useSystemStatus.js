import { useEffect, useState } from 'react'
import { checkHealth, checkReadiness } from '../services/api.js'

const initialStatus = { backend: 'checking', database: 'waiting' }

export default function useSystemStatus() {
  const [status, setStatus] = useState(initialStatus)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller

    async function check() {
      try {
        await checkHealth(signal)
      } catch (error) {
        if (!signal.aborted) {
          setStatus({
            backend: error.name === 'TimeoutError' ? 'timeout' : 'unavailable',
            database: 'waiting',
          })
        }
        return
      }
      if (signal.aborted) return
      setStatus({ backend: 'online', database: 'checking' })
      try {
        const database = await checkReadiness(signal)
        if (!signal.aborted) setStatus({ backend: 'online', database })
      } catch (error) {
        if (!signal.aborted) {
          setStatus({ backend: 'online', database: error.name === 'TimeoutError' ? 'timeout' : 'unknown' })
        }
      }
    }

    void check()
    return () => controller.abort()
  }, [attempt])

  function retry() {
    setStatus(initialStatus)
    setAttempt((previous) => previous + 1)
  }

  return { ...status, retry }
}
