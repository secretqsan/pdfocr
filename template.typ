#import "@preview/cmarker:0.1.10"
#import "@preview/mitex:0.2.7": *
#show table: t => {
  if t.columns.all(c => c == auto) {
    table(
      columns: (1fr,) * t.columns.len(),
      align: t.align,
      stroke: t.stroke,
      inset: t.inset,
      ..t.children,
    )
  } else {
    t
  }
}