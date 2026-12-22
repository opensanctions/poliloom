// Height in em units - scales with font size
const DIGIT_HEIGHT_EM = 1.8

function DigitWheel({ digit }: { digit: number }) {
  return (
    <div
      className="relative overflow-hidden bg-surface-muted border-x border-border-muted first:border-l-0 first:rounded-l last:border-r-0 last:rounded-r"
      style={{ height: `${DIGIT_HEIGHT_EM}em`, width: '1.1em' }}
    >
      <div
        className="absolute w-full transition-transform duration-500 ease-out"
        style={{
          transform: `translateY(-${digit * DIGIT_HEIGHT_EM}em)`,
        }}
      >
        {[0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => (
          <div
            key={n}
            className="flex items-center justify-center text-foreground-secondary font-semibold leading-none tabular-nums"
            style={{ height: `${DIGIT_HEIGHT_EM}em` }}
          >
            {n}
          </div>
        ))}
      </div>
    </div>
  )
}

export function SpinningCounter({ value }: { value: number }) {
  const digits = `0${value}`.padStart(4, '0').split('').map(Number)

  return (
    <div
      aria-hidden="true"
      className="inline-flex items-center bg-surface border border-border rounded-md overflow-hidden"
    >
      {digits.map((digit, index) => (
        <DigitWheel key={index} digit={digit} />
      ))}
    </div>
  )
}
