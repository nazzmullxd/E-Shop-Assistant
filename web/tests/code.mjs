import ts from 'typescript';

const cache = new Map();
function parse(source) {
  if (cache.has(source)) return cache.get(source);
  const file = ts.createSourceFile(
    'source.tsx',
    source,
    ts.ScriptTarget.Latest,
    true,
    ts.ScriptKind.TSX
  );
  const tokens = [];
  function visit(node) {
    const children = node.getChildren(file);
    if (children.length) {
      children.forEach(visit);
    } else {
      const text = ts.isStringLiteral(node) ? JSON.stringify(node.text) : node.getText(file);
      const start = node.getStart(file);
      const parts = ts.isIdentifier(node) && text.includes('-') ? text.split(/(-)/) : [text];
      let offset = 0;
      for (const part of parts) {
        if (part) tokens.push({ text: part, start: start + offset });
        offset += part.length;
      }
    }
  }
  visit(file);
  const result = {
    tokens: tokens.filter(
      (token, index) => token.text !== ',' || !['}', ']', ')'].includes(tokens[index + 1]?.text)
    ),
    valid: file.parseDiagnostics.length === 0,
  };
  cache.set(source, result);
  return result;
}

export function indexOfCode(source, fragment, fromIndex = 0) {
  const input = parse(source).tokens;
  const expected = [];
  const scanner = ts.createScanner(ts.ScriptTarget.Latest, true, ts.LanguageVariant.JSX, fragment);
  let kind;
  while ((kind = scanner.scan()) !== ts.SyntaxKind.EndOfFileToken) {
    expected.push(
      kind === ts.SyntaxKind.StringLiteral
        ? JSON.stringify(scanner.getTokenValue())
        : scanner.getTokenText()
    );
  }
  const find = parts =>
    input.findIndex(
      (entry, index) =>
        entry.start >= fromIndex &&
        parts.every((token, offset) => input[index + offset]?.text === token)
    );
  let index = find(expected);
  if (index === -1) {
    const parsed = parse(fragment);
    if (parsed.valid) index = find(parsed.tokens.map(token => token.text));
  }
  return index === -1 ? -1 : input[index].start;
}

export function includesCode(source, fragment) {
  return (
    source.includes(fragment) ||
    source.replace(/\s+/g, ' ').includes(fragment.replace(/\s+/g, ' ')) ||
    indexOfCode(source, fragment) !== -1
  );
}
