/** Keep the full text for assistive technology and joined scripts. Only
 * animate Latin headings, where each letter can stand on its own. */
export function KineticTitle({title}: {title: string}) {
  if (!/^[a-zA-Z ]+$/.test(title)) return <h1>{title}</h1>;
  return (
    <h1 className="type-wave" aria-label={title}>
      {Array.from(title, (letter, i) => {
        const glyph = letter === ' ' ? '\u00a0' : letter;
        return (
          <span key={i} aria-hidden="true" data-glyph={glyph}>
            <span style={{animationDelay: i * 21 + 'ms'}}>{glyph}</span>
          </span>
        );
      })}
    </h1>
  );
}
