// Reload the session from the proxy's latest cookie when leaving live review.
export async function fetchPolitician(path: string, options?: RequestInit) {
  const response = await fetch(`/api/politicians/${path}`, options)
  if (response.status === 401) {
    location.replace('/login')
    return
  }
  if (response.status === 403 || response.status === 503) {
    const body = await response
      .clone()
      .json()
      .catch(() => null)
    if (body?.code === 'review-paused') {
      location.replace('/setup')
      return
    }
  }
  return response
}
