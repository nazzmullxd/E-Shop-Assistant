
import type {Metadata} from 'next';
import type {ReactNode} from 'react';
import '../styles/base.css';
import '../styles/tokens.css';
import '../styles/auth.css';
import '../styles/manager-workspace.css';
import '../styles/customer.css';
import '../styles/account.css';

export const metadata:Metadata={
  title:'SmartStock | AI-Powered E-Shopping',
  description:'SmartStock combines e-shopping, stock management, AI customer support, and management assistance.',
  robots:{index:false,follow:false}, // Keep pre-release deployments out of search results.
};
export default function RootLayout({children}:Readonly<{children:ReactNode}>) {
  return <html lang="en"><head>
    <link rel="stylesheet" href="/vendor/bootstrap-5.3.3.min.css" />
  </head><body className="shop-page smartstock-home">
    {(process.env.SMARTSTOCK_PREVIEW_ONLY==='1' || process.env.SMARTSTOCK_FRONTEND_ONLY==='1') && <aside role="status" style={{padding:'0.75rem 1rem',background:'#fff3cd',color:'#594500',textAlign:'center'}}>
      {process.env.SMARTSTOCK_PREVIEW_ONLY==='1' ? 'SmartStock preview. ' : 'SmartStock service setup. '}
      Shopping, accounts and AI support are unavailable until the service is connected.
    </aside>}
    <a className="skip-navigation" href="#main-content">Skip to main content</a>{children}
  </body></html>;
}
