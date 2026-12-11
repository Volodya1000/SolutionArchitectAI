import type { ComponentProps, ReactNode } from 'react';

export function FormFields({
  legend,
  children,
  className = '',
  ...props
}: ComponentProps<'fieldset'> & { legend: ReactNode }) {
  return (
    <fieldset {...props} className={`command-fields ${className}`}>
      <legend>{legend}</legend>
      {children}
    </fieldset>
  );
}
