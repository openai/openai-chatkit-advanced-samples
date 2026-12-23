/// <reference types="vite/client" />

declare module "*.png?inline" {
  const value: string;
  export default value;
}

interface ImportMetaEnv {
  readonly VITE_SUPPORT_API_BASE?: string;
  readonly VITE_SUPPORT_CHATKIT_API_DOMAIN_KEY?: string;
  readonly VITE_SUPPORT_CHATKIT_API_URL?: string;
  readonly VITE_SUPPORT_CUSTOMER_URL?: string;
}
