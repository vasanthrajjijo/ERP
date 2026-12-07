import { createContext, useContext, useState } from 'react'

const STRINGS = {
  en: {
    brand: 'kottravai',
    subBrand: 'rural artisan cluster erp',
    Dashboard: 'Dashboard',
    'Sale Orders': 'Orders',
    'Purchase Orders': 'Materials & PO',
    'Manufacturing Orders': 'Production',
    'Bills of Materials': 'Craft Recipes',
    Products: 'Catalog & Stock',
    Customers: 'Buyers',
    Warehouse: 'Cluster Store',
    Invoices: 'Invoices & Bills',
    'Quality Control': 'Quality',
    'Artisans & Wages': 'Artisans & Wages',
    'AI Insights': 'AI Co-Pilot',
    Reports: 'Reports',
    Analytics: 'Analytics',
    'Audit Logs': 'Audit Logs',
    'User Management': 'Users',
    'My Orders': 'My Orders',
    'Shop Products': 'Craft Catalog',
  },
  ta: {
    brand: 'கொற்றவை',
    subBrand: 'கிராமிய கைவினை ERP',
    Dashboard: 'முகப்பு',
    'Sale Orders': 'ஆர்டர்கள்',
    'Purchase Orders': 'மூலப்பொருள்',
    'Manufacturing Orders': 'உற்பத்தி',
    'Bills of Materials': 'தயாரிப்பு விதி',
    Products: 'பொருட்கள்',
    Customers: 'வாங்குபவர்',
    Warehouse: 'கிடங்கு',
    Invoices: 'பில்கள்',
    'Quality Control': 'தரக்கட்டுப்பாடு',
    'Artisans & Wages': 'கைவினைஞர் & கூலி',
    'AI Insights': 'AI ஆலோசகர்',
    Reports: 'அறிக்கைகள்',
    Analytics: 'பகுப்பாய்வு',
    'Audit Logs': 'பதிவுகள்',
    'User Management': 'பயனர்கள்',
    'My Orders': 'என் ஆர்டர்கள்',
    'Shop Products': 'பொருட்கள்',
  },
  hi: {
    brand: 'कोत्रवई',
    subBrand: 'ग्रामीण कारीगर क्लस्टर ERP',
    Dashboard: 'डैशबोर्ड',
    'Sale Orders': 'ऑर्डर',
    'Purchase Orders': 'कच्चा माल',
    'Manufacturing Orders': 'उत्पादन',
    'Bills of Materials': 'शिल्प नुस्खा',
    Products: 'उत्पाद सूची',
    Customers: 'खरीदार',
    Warehouse: 'भंडार',
    Invoices: 'बिल व चालान',
    'Quality Control': 'गुणवत्ता जांच',
    'Artisans & Wages': 'कारीगर व मजदूरी',
    'AI Insights': 'AI सहायक',
    Reports: 'रिपोर्ट',
    Analytics: 'विश्लेषण',
    'Audit Logs': 'ऑडिट लॉग',
    'User Management': 'उपयोगकर्ता',
    'My Orders': 'मेरे ऑर्डर',
    'Shop Products': 'उत्पाद',
  },
}

const LangCtx = createContext(null)

export function LangProvider({ children }) {
  const [lang, setLangState] = useState(() => localStorage.getItem('kottravai_lang') || 'en')
  const setLang = (next) => {
    localStorage.setItem('kottravai_lang', next)
    setLangState(next)
  }
  const t = (key) => STRINGS[lang]?.[key] || STRINGS.en[key] || key
  return (
    <LangCtx.Provider value={{ lang, setLang, t }}>
      {children}
    </LangCtx.Provider>
  )
}

export const useLang = () => useContext(LangCtx)
