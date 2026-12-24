// Whether new instances can be made with Odoo (ODOO_ENABLED), and whether the pages that are only for Odoo have a use
// here: it is offered, or something of it exists (web/v1/session.py). Both, where the session does not say.

import { createContext, useContext } from "react";

export const ODOO = { offered: true, shown: true };
/** Given by the signed-in session (components/Session.tsx). */
export const OdooContext = createContext(ODOO);
export const useOdoo = () => useContext(OdooContext);
