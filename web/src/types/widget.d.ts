/** Token que o servidor do site assina para a pessoa; `null` é quem não entrou. */
type AutomataIdentityToken = string | null;
type AutomataIdentity =
  AutomataIdentityToken | (() => AutomataIdentityToken | Promise<AutomataIdentityToken>);

interface Window {
  /** Chat do site (ADR-0060), criado por /widget.js na página do cliente. */
  AutomataWidget?: {
    open: () => void;
    close: () => void;
    identify: (identity: AutomataIdentity) => void;
  };
}
