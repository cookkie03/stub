// The Stub mark: a rounded, punched cloakroom stub crossed by four wheel hues (DESIGN.md).
const mark = id => `<defs><clipPath id="${id}"><path d="M174 96h48a34 34 0 0 0 68 0h48a18 18 0 0 1 18 18v284a18 18 0 0 1-18 18H174a18 18 0 0 1-18-18V114a18 18 0 0 1 18-18z"/></clipPath></defs><path d="M174 96h48a34 34 0 0 0 68 0h48a18 18 0 0 1 18 18v284a18 18 0 0 1-18 18H174a18 18 0 0 1-18-18V114a18 18 0 0 1 18-18z" fill="#121212"/><g clip-path="url(#${id})"><g transform="rotate(-24 256 290)"><rect x="40" y="242" width="432" height="24" fill="#FF5A1F"/><rect x="40" y="266" width="432" height="24" fill="#2B47FF"/><rect x="40" y="290" width="432" height="24" fill="#B9E22E"/><rect x="40" y="314" width="432" height="24" fill="#D02A77"/></g></g>`

export function Logo({ height = 29, id = 'logo-t' }) {
  return <svg width={Math.round(height * 204 / 324)} height={height} viewBox="154 94 204 324" aria-hidden="true"
    dangerouslySetInnerHTML={{ __html: mark(id) }} />
}
