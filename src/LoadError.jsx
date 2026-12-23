/** A first load that failed: what is missing, why in small print, and the way to try again. */
export function LoadError({ what, message, onRetry }) {
  return <div className="empty load-error" role="alert"><h2>Couldn’t load {what}</h2><p>{message}</p>
    <button type="button" className="btn" onClick={onRetry}>Try again</button></div>
}
