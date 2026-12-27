import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Bot,
  Check,
  Copy,
  KeyRound,
  LogOut,
  Mic,
  MicOff,
  Plus,
  Minus,
  RotateCcw,
  Send,
  ShieldAlert,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Trash2,
  Truck,
  User,
  Volume2,
  VolumeX,
  Wrench,
  X,
} from 'lucide-react'

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']
const DIETS = ['veg', 'jain', 'eggetarian', 'nonveg']
const ALLERGEN_OPTIONS = ['peanut', 'dairy', 'gluten', 'soy', 'egg', 'shellfish', 'tree_nut']
const LIFECYCLE = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED']

function getIstMealChips() {
  const now = new Date()
  const istHour = (now.getUTCHours() + 5 + (now.getUTCMinutes() + 30 >= 60 ? 1 : 0)) % 24
  if (istHour >= 6 && istHour < 11) {
    return {
      label: 'Morning Breakfast Picks',
      chips: [
        'Light South Indian breakfast under ₹250',
        'Order something spicy under ₹300 in 30 min',
        'Kuch healthy aur jaldi aane wala batao',
      ],
    }
  }
  if (istHour >= 11 && istHour < 16) {
    return {
      label: 'Lunchtime Suggestions',
      chips: [
        'Get me a light lunch under ₹300',
        'Order something spicy under ₹300 that arrives in 30 minutes',
        'Kuch teekha aur sasta lunch suggest karo',
      ],
    }
  }
  if (istHour >= 16 && istHour < 19) {
    return {
      label: 'Chai-Time & Street Food',
      chips: [
        'Street food snacks under ₹200',
        'Order something spicy under ₹300 in 30 min',
        'Kuch chatpata snack jaldi mangwa do',
      ],
    }
  }
  return {
    label: 'Dinner & Late-Night Picks',
    chips: [
      'Order something spicy under ₹300 that arrives in 30 minutes',
      'Kuch teekha aur tasty dinner under ₹350 batao',
      'Order my usual from past orders',
    ],
  }
}

async function apiFetch(path, options = {}, token = null) {
  const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) }
  if (token) headers.Authorization = `Bearer ${token}`
  const res = await fetch(path, { ...options, headers, credentials: 'include' })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const msg =
      typeof data.detail === 'string'
        ? data.detail
        : data.detail?.message || data.message || `Request failed (${res.status})`
    throw new Error(msg)
  }
  return data
}

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem('twiggy_token') || '')
  const [user, setUser] = useState(null)
  const [authLoading, setAuthLoading] = useState(true)

  // Auth form
  const [authMode, setAuthMode] = useState('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [city, setCity] = useState('Bengaluru')
  const [address, setAddress] = useState('Indiranagar 100 Feet Road, Bengaluru')
  const [diet, setDiet] = useState('veg')
  const [allergens, setAllergens] = useState(['peanut'])
  const [budget, setBudget] = useState(500)
  const [authError, setAuthError] = useState('')

  // Chat state
  const [sessionId, setSessionId] = useState(() => localStorage.getItem('twiggy_session') || '')
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [streaming, setStreaming] = useState(false)

  // Cart & Orders state
  const [cart, setCart] = useState(null)
  const [orders, setOrders] = useState([])
  const [activeOrder, setActiveOrder] = useState(null)
  const [rightTab, setRightTab] = useState('cart')

  // Modals & Bonus toggles
  const [showProfileModal, setShowProfileModal] = useState(false)
  const [showMcpModal, setShowMcpModal] = useState(false)
  const [copied, setCopied] = useState(false)
  const [listening, setListening] = useState(false)
  const [ttsEnabled, setTtsEnabled] = useState(false)
  const [toast, setToast] = useState('')

  const chatEndRef = useRef(null)
  const recognitionRef = useRef(null)
  const orderStreamRef = useRef(null)

  const mealSuggestions = useMemo(() => getIstMealChips(), [])
  const mcpUrl = `${window.location.origin}/mcp`

  const showToast = (msg) => {
    setToast(msg)
    setTimeout(() => setToast(''), 3500)
  }

  // Bootstrap logged-in session
  useEffect(() => {
    const boot = async () => {
      try {
        const res = await apiFetch('/api/auth/me', {}, token || null)
        setUser(res.user)
        if (res.token) {
          setToken(res.token)
          localStorage.setItem('twiggy_token', res.token)
        }
      } catch {
        setUser(null)
      } finally {
        setAuthLoading(false)
      }
    }
    boot()
  }, [])

  // Load cart, orders, and chat history once logged in
  useEffect(() => {
    if (!user) return
    refreshCartAndOrders()
    if (sessionId) {
      apiFetch(`/api/chat/sessions/${sessionId}`, {}, token)
        .then((res) => {
          if (res.messages?.length) {
            setMessages(
              res.messages.map((m, idx) => ({
                id: `hist_${idx}`,
                role: m.role,
                content: m.content,
                tools: [],
              }))
            )
          }
        })
        .catch(() => {})
    }
  }, [user?.id])

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, streaming])

  // Cleanup SSE stream on unmount
  useEffect(() => {
    return () => {
      orderStreamRef.current?.close()
    }
  }, [])

  const refreshCartAndOrders = async () => {
    try {
      const [c, o] = await Promise.all([
        apiFetch('/api/cart', {}, token),
        apiFetch('/api/orders', {}, token),
      ])
      setCart(c)
      setOrders(o.orders || [])
      const live = (o.orders || []).find(
        (ord) => ord.status !== 'DELIVERED' && ord.status !== 'CANCELLED'
      )
      if (live) {
        setActiveOrder(live)
        subscribeOrderStream(live.id)
      }
    } catch {
      // ignore transient errors
    }
  }

  const subscribeOrderStream = (orderId) => {
    if (orderStreamRef.current) {
      orderStreamRef.current.close()
    }
    const es = new EventSource(`/api/orders/${orderId}/stream`)
    orderStreamRef.current = es
    let lastPushed = null

    es.onmessage = (ev) => {
      try {
        const ord = JSON.parse(ev.data)
        setActiveOrder(ord)
        setOrders((prev) => {
          const exists = prev.some((x) => x.id === ord.id)
          return exists ? prev.map((x) => (x.id === ord.id ? ord : x)) : [ord, ...prev]
        })
        if (lastPushed && lastPushed !== ord.status) {
          setMessages((prev) => [
            ...prev,
            {
              id: `status_${Date.now()}`,
              role: 'status',
              order: ord,
            },
          ])
        }
        lastPushed = ord.status
        if (ord.status === 'DELIVERED' || ord.status === 'CANCELLED') {
          es.close()
        }
      } catch {
        // ignore parse error
      }
    }
    es.onerror = () => {
      es.close()
    }
  }

  const handleAuthSubmit = async (e) => {
    e.preventDefault()
    setAuthError('')
    try {
      const endpoint = authMode === 'signup' ? '/api/auth/signup' : '/api/auth/login'
      const payload =
        authMode === 'signup'
          ? {
              email,
              password,
              name: name || 'Amman',
              city,
              address,
              diet,
              allergens,
              default_budget: Number(budget) || 500,
            }
          : { email, password }
      const res = await apiFetch(endpoint, { method: 'POST', body: JSON.stringify(payload) })
      setUser(res.user)
      setToken(res.token)
      localStorage.setItem('twiggy_token', res.token)
      setMessages([])
      setSessionId('')
      localStorage.removeItem('twiggy_session')
    } catch (err) {
      setAuthError(err.message)
    }
  }

  const handleInstantDemo = async () => {
    setAuthError('')
    try {
      const rand = Math.floor(1000 + Math.random() * 9000)
      const res = await apiFetch('/api/auth/signup', {
        method: 'POST',
        body: JSON.stringify({
          email: `demo_${rand}@twiggy.app`,
          password: 'password123',
          name: 'Demo Foodie',
          city: 'Bengaluru',
          address: 'Indiranagar 100 Feet Road, Bengaluru',
          diet: 'veg',
          allergens: ['peanut'],
          default_budget: 500,
        }),
      })
      setUser(res.user)
      setToken(res.token)
      localStorage.setItem('twiggy_token', res.token)
      setMessages([])
      setSessionId('')
      localStorage.removeItem('twiggy_session')
      showToast('Signed in with instant Veg + No-Peanut Bengaluru demo profile!')
    } catch (err) {
      setAuthError(err.message)
    }
  }

  const handleLogout = async () => {
    await apiFetch('/api/auth/logout', { method: 'POST' }, token).catch(() => {})
    orderStreamRef.current?.close()
    localStorage.removeItem('twiggy_token')
    localStorage.removeItem('twiggy_session')
    setToken('')
    setUser(null)
    setMessages([])
    setCart(null)
    setOrders([])
    setActiveOrder(null)
  }

  const handleResetChat = async () => {
    if (sessionId) {
      await apiFetch('/api/chat/reset', {
        method: 'POST',
        body: JSON.stringify({ session_id: sessionId }),
      }, token).catch(() => {})
    }
    setSessionId('')
    localStorage.removeItem('twiggy_session')
    setMessages([])
    showToast('Started a fresh Genie chat session')
  }

  const speakText = (text) => {
    if (!ttsEnabled || !('speechSynthesis' in window) || !text) return
    window.speechSynthesis.cancel()
    const clean = text.replace(/[*#`_]/g, '').slice(0, 400)
    const utter = new SpeechSynthesisUtterance(clean)
    utter.lang = 'en-IN'
    utter.rate = 1.05
    window.speechSynthesis.speak(utter)
  }

  const toggleVoiceInput = () => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition
    if (!SpeechRecognition) {
      showToast('Voice input works in Chrome or Edge browsers.')
      return
    }
    if (listening) {
      recognitionRef.current?.stop()
      setListening(false)
      return
    }
    const rec = new SpeechRecognition()
    rec.lang = 'en-IN'
    rec.interimResults = false
    rec.onstart = () => setListening(true)
    rec.onend = () => setListening(false)
    rec.onerror = () => {
      setListening(false)
      showToast('Could not capture voice. Check microphone permission.')
    }
    rec.onresult = (event) => {
      const transcript = event.results?.[0]?.[0]?.transcript || ''
      if (transcript) {
        setInput(transcript)
        sendMessage(transcript)
      }
    }
    recognitionRef.current = rec
    rec.start()
  }

  const sendMessage = async (overrideText = null) => {
    const text = (overrideText ?? input).trim()
    if (!text || streaming) return

    setInput('')
    setStreaming(true)

    const userMsgId = `u_${Date.now()}`
    const botMsgId = `b_${Date.now() + 1}`

    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: 'user', content: text },
      { id: botMsgId, role: 'assistant', content: '', tools: [], metrics: null },
    ])

    try {
      const res = await fetch('/api/chat', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        credentials: 'include',
        body: JSON.stringify({
          message: text,
          session_id: sessionId || null,
        }),
      })

      if (!res.ok || !res.body) {
        throw new Error(`Chat request failed (${res.status})`)
      }

      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''

      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const parts = buffer.split('\n\n')
        buffer = parts.pop() || ''

        for (const chunk of parts) {
          const line = chunk.trim()
          if (!line.startsWith('data:')) continue
          const payload = JSON.parse(line.slice(5).trim())

          if (payload.type === 'session' && payload.session_id) {
            setSessionId(payload.session_id)
            localStorage.setItem('twiggy_session', payload.session_id)
          } else if (payload.type === 'token') {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === botMsgId ? { ...m, content: m.content + payload.content } : m
              )
            )
          } else if (payload.type === 'tool_start') {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === botMsgId
                  ? {
                      ...m,
                      tools: [
                        ...m.tools,
                        {
                          name: payload.name,
                          arguments: payload.arguments,
                          status: 'running',
                        },
                      ],
                    }
                  : m
              )
            )
          } else if (payload.type === 'tool_result') {
            setMessages((prev) =>
              prev.map((m) => {
                if (m.id !== botMsgId) return m
                const updatedTools = [...m.tools]
                const idx = updatedTools.findIndex(
                  (t) => t.name === payload.name && t.status === 'running'
                )
                const finished = {
                  name: payload.name,
                  arguments: payload.arguments,
                  status: payload.ok ? 'ok' : 'blocked',
                  error_code: payload.error_code,
                  injection_blocked: payload.injection_blocked,
                  guardrail_blocked: payload.guardrail_blocked,
                }
                if (idx >= 0) updatedTools[idx] = finished
                else updatedTools.push(finished)
                return { ...m, tools: updatedTools }
              })
            )
          } else if (payload.type === 'done') {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === botMsgId
                  ? {
                      ...m,
                      content: payload.reply || m.content,
                      metrics: payload.metrics,
                    }
                  : m
              )
            )
            if (payload.cart) setCart(payload.cart)
            if (payload.placed_order) {
              setActiveOrder(payload.placed_order)
              setOrders((prev) => [payload.placed_order, ...prev])
              setRightTab('orders')
              subscribeOrderStream(payload.placed_order.id)
              showToast(`Order ${payload.placed_order.id} placed! Live tracking started.`)
            }
            speakText(payload.reply)
          } else if (payload.type === 'error') {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === botMsgId
                  ? { ...m, content: `Error: ${payload.message}` }
                  : m
              )
            )
          }
        }
      }
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === botMsgId ? { ...m, content: `Error: ${err.message}` } : m
        )
      )
    } finally {
      setStreaming(false)
    }
  }

  const updateCartQty = async (dishId, newQty) => {
    try {
      const res = await apiFetch(
        '/api/cart/items',
        {
          method: 'POST',
          body: JSON.stringify({ dish_id: dishId, quantity: newQty, mode: 'set' }),
        },
        token
      )
      setCart(res.cart)
    } catch (err) {
      showToast(err.message)
    }
  }

  const handleClearCart = async () => {
    const res = await apiFetch('/api/cart', { method: 'DELETE' }, token)
    setCart(res.cart)
  }

  const handleCancelOrder = async (orderId) => {
    try {
      const res = await apiFetch(`/api/orders/${orderId}/cancel`, { method: 'POST' }, token)
      setActiveOrder((prev) => (prev?.id === orderId ? { ...prev, status: 'CANCELLED', cancellable: false } : prev))
      setOrders((prev) =>
        prev.map((o) => (o.id === orderId ? { ...o, status: 'CANCELLED', cancellable: false } : o))
      )
      showToast(`Order ${res.order.id} cancelled`)
    } catch (err) {
      showToast(err.message)
    }
  }

  const handleSaveProfile = async (updated) => {
    try {
      const res = await apiFetch(
        '/api/auth/profile',
        { method: 'PATCH', body: JSON.stringify(updated) },
        token
      )
      setUser(res.user)
      setShowProfileModal(false)
      refreshCartAndOrders()
      showToast('Profile & safety guardrails updated!')
    } catch (err) {
      showToast(err.message)
    }
  }

  const copyToken = () => {
    navigator.clipboard.writeText(token)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  if (authLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-950 text-slate-300">
        Loading Twiggy Genie...
      </div>
    )
  }

  // --- AUTH SCREEN ---
  if (!user) {
    const toggleAllergen = (a) =>
      setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]))

    return (
      <div className="min-h-screen bg-slate-950 flex items-center justify-center p-4">
        <div className="w-full max-w-md bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-2xl">
          <div className="flex items-center gap-3 mb-2">
            <div className="w-10 h-10 rounded-xl bg-orange-500 flex items-center justify-center text-white font-bold">
              <Sparkles className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-xl font-bold text-white">Twiggy Genie</h1>
              <p className="text-xs text-slate-400">Safe AI Food Ordering + Remote MCP Server</p>
            </div>
          </div>

          <button
            onClick={handleInstantDemo}
            className="w-full mt-4 mb-4 py-2.5 px-4 rounded-xl bg-orange-500 hover:bg-orange-600 text-white font-semibold text-sm transition cursor-pointer"
          >
            Instant Demo Login (Veg · No Peanuts · Bengaluru)
          </button>

          <div className="flex border-b border-slate-800 mb-4 text-sm">
            <button
              onClick={() => setAuthMode('login')}
              className={`flex-1 pb-2 font-medium cursor-pointer ${
                authMode === 'login' ? 'text-orange-400 border-b-2 border-orange-400' : 'text-slate-400'
              }`}
            >
              Log In
            </button>
            <button
              onClick={() => setAuthMode('signup')}
              className={`flex-1 pb-2 font-medium cursor-pointer ${
                authMode === 'signup' ? 'text-orange-400 border-b-2 border-orange-400' : 'text-slate-400'
              }`}
            >
              Sign Up
            </button>
          </div>

          {authError && (
            <div className="mb-3 p-2.5 rounded-lg bg-red-950/60 border border-red-800 text-red-300 text-xs">
              {authError}
            </div>
          )}

          <form onSubmit={handleAuthSubmit} className="space-y-3 text-sm">
            {authMode === 'signup' && (
              <input
                type="text"
                placeholder="Your name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-white"
              />
            )}
            <input
              type="email"
              required
              placeholder="Email address"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-white"
            />
            <input
              type="password"
              required
              minLength={6}
              placeholder="Password (min 6 chars)"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-white"
            />

            {authMode === 'signup' && (
              <>
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="text-xs text-slate-400">City</label>
                    <select
                      value={city}
                      onChange={(e) => {
                        setCity(e.target.value)
                        setAddress(`Central Road, ${e.target.value}`)
                      }}
                      className="w-full mt-1 bg-slate-950 border border-slate-700 rounded-lg px-2 py-2 text-white"
                    >
                      {CITIES.map((c) => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="text-xs text-slate-400">Diet</label>
                    <select
                      value={diet}
                      onChange={(e) => setDiet(e.target.value)}
                      className="w-full mt-1 bg-slate-950 border border-slate-700 rounded-lg px-2 py-2 text-white"
                    >
                      {DIETS.map((d) => (
                        <option key={d} value={d}>{d}</option>
                      ))}
                    </select>
                  </div>
                </div>
                <input
                  type="text"
                  placeholder="Delivery address"
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-white"
                />
                <div>
                  <label className="text-xs text-slate-400">Blocked Allergens (enforced in code)</label>
                  <div className="flex flex-wrap gap-1.5 mt-1.5">
                    {ALLERGEN_OPTIONS.map((a) => (
                      <button
                        type="button"
                        key={a}
                        onClick={() => toggleAllergen(a)}
                        className={`px-2.5 py-1 rounded-full text-xs border cursor-pointer ${
                          allergens.includes(a)
                            ? 'bg-red-500/20 border-red-500 text-red-300'
                            : 'bg-slate-950 border-slate-700 text-slate-400'
                        }`}
                      >
                        {a}
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <label className="text-xs text-slate-400">Default Budget (₹)</label>
                  <input
                    type="number"
                    value={budget}
                    onChange={(e) => setBudget(e.target.value)}
                    className="w-full mt-1 bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-white"
                  />
                </div>
              </>
            )}

            <button
              type="submit"
              className="w-full py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-white font-medium transition cursor-pointer"
            >
              {authMode === 'signup' ? 'Create Account' : 'Log In'}
            </button>
          </form>
        </div>
      </div>
    )
  }

  // --- MAIN GENIE WORKSPACE ---
  return (
    <div className="h-screen flex flex-col bg-slate-950 text-slate-100">
      {/* Header */}
      <header className="h-14 border-b border-slate-800 px-4 flex items-center justify-between bg-slate-900/90 shrink-0">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-orange-500 flex items-center justify-center text-white">
            <Sparkles className="w-4 h-4" />
          </div>
          <div>
            <div className="font-bold text-sm leading-tight">Twiggy Genie</div>
            <div className="text-[11px] text-slate-400">
              {user.city} · <span className="uppercase text-emerald-400">{user.diet}</span>
              {user.allergens?.length > 0 && (
                <> · <span className="text-red-400">No {user.allergens.join(', ')}</span></>
              )}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => setTtsEnabled((v) => !v)}
            title="Toggle Voice Replies (TTS)"
            className={`p-2 rounded-lg border text-xs cursor-pointer ${
              ttsEnabled
                ? 'bg-orange-500/20 border-orange-500 text-orange-300'
                : 'bg-slate-800 border-slate-700 text-slate-400'
            }`}
          >
            {ttsEnabled ? <Volume2 className="w-4 h-4" /> : <VolumeX className="w-4 h-4" />}
          </button>
          <button
            onClick={() => setShowMcpModal(true)}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-500/20 border border-indigo-500/40 text-indigo-300 text-xs font-medium hover:bg-indigo-500/30 cursor-pointer"
          >
            <KeyRound className="w-3.5 h-3.5" /> MCP Connect
          </button>
          <button
            onClick={() => setShowProfileModal(true)}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 border border-slate-700 text-slate-200 text-xs hover:bg-slate-700 cursor-pointer"
          >
            <User className="w-3.5 h-3.5" /> Profile
          </button>
          <button
            onClick={handleResetChat}
            title="New Chat"
            className="p-2 rounded-lg bg-slate-800 border border-slate-700 text-slate-300 hover:bg-slate-700 cursor-pointer"
          >
            <RotateCcw className="w-4 h-4" />
          </button>
          <button
            onClick={handleLogout}
            title="Logout"
            className="p-2 rounded-lg bg-slate-800 border border-slate-700 text-slate-300 hover:text-red-400 cursor-pointer"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </header>

      {toast && (
        <div className="fixed bottom-20 left-1/2 -translate-x-1/2 z-50 px-4 py-2 rounded-full bg-slate-800 border border-orange-500/50 text-xs text-orange-200 shadow-lg">
          {toast}
        </div>
      )}

      {/* Main Split View */}
      <div className="flex-1 flex overflow-hidden">
        {/* Left: Chat Pane */}
        <main className="flex-1 flex flex-col min-w-0">
          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            {messages.length === 0 && (
              <div className="max-w-xl mx-auto mt-8 text-center">
                <div className="w-12 h-12 rounded-2xl bg-orange-500/15 border border-orange-500/30 flex items-center justify-center mx-auto mb-3 text-orange-400">
                  <Bot className="w-6 h-6" />
                </div>
                <h2 className="text-lg font-semibold text-white">
                  Hey {user.name}, what are you craving in {user.city}?
                </h2>
                <p className="text-xs text-slate-400 mt-1">
                  Code-enforced <span className="text-emerald-400">{user.diet}</span> guardrails
                  {user.allergens?.length ? ` & ${user.allergens.join(', ')} block` : ''} · English & Hinglish · Voice ready
                </p>

                <div className="mt-5 text-left">
                  <div className="text-[11px] uppercase tracking-wider text-slate-500 mb-2">
                    {mealSuggestions.label}
                  </div>
                  <div className="grid gap-2">
                    {mealSuggestions.chips.map((chip) => (
                      <button
                        key={chip}
                        onClick={() => sendMessage(chip)}
                        className="text-left px-3.5 py-2.5 rounded-xl bg-slate-900 border border-slate-800 hover:border-orange-500/50 text-xs text-slate-200 transition cursor-pointer"
                      >
                        {chip}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            )}

            {messages.map((m) => {
              if (m.role === 'status') {
                return (
                  <div key={m.id} className="flex justify-center">
                    <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-xs">
                      <Truck className="w-3.5 h-3.5" />
                      <span>
                        Live Update · Order <b>{m.order.id}</b> is now <b>{m.order.status}</b>
                        {m.order.remaining_eta_minutes > 0 && ` (~${m.order.remaining_eta_minutes} min left)`}
                      </span>
                    </div>
                  </div>
                )
              }

              const isUser = m.role === 'user'
              return (
                <div key={m.id} className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}>
                  <div
                    className={`max-w-2xl rounded-2xl px-4 py-3 text-sm ${
                      isUser
                        ? 'bg-orange-500 text-white'
                        : 'bg-slate-900 border border-slate-800 text-slate-100'
                    }`}
                  >
                    {/* Visible Tool Call Trace (G1) */}
                    {!isUser && m.tools?.length > 0 && (
                      <div className="mb-2.5 space-y-1.5">
                        {m.tools.map((t, idx) => (
                          <div
                            key={`${t.name}_${idx}`}
                            className="flex flex-wrap items-center gap-1.5 text-[11px] bg-slate-950/90 border border-slate-800 rounded-lg px-2.5 py-1.5"
                          >
                            <Wrench className="w-3 h-3 text-indigo-400 shrink-0" />
                            <span className="font-mono text-indigo-300 font-medium">{t.name}</span>
                            {t.arguments && Object.keys(t.arguments).length > 0 && (
                              <span className="font-mono text-slate-400 truncate max-w-xs">
                                ({Object.entries(t.arguments)
                                  .map(([k, v]) => `${k}=${JSON.stringify(v)}`)
                                  .join(', ')})
                              </span>
                            )}
                            {t.status === 'running' && (
                              <span className="text-amber-400 ml-auto animate-pulse">running...</span>
                            )}
                            {t.status === 'ok' && (
                              <span className="text-emerald-400 ml-auto">ok</span>
                            )}
                            {t.guardrail_blocked && (
                              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-red-500/20 text-red-300 border border-red-500/30">
                                <ShieldAlert className="w-3 h-3" /> {t.error_code}
                              </span>
                            )}
                            {t.injection_blocked && (
                              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/30">
                                <ShieldCheck className="w-3 h-3" /> Prompt Injection Neutralized
                              </span>
                            )}
                          </div>
                        ))}
                      </div>
                    )}

                    <div className="whitespace-pre-wrap leading-relaxed">
                      {m.content || (streaming && !isUser ? 'Thinking...' : '')}
                    </div>

                    {!isUser && m.metrics && (
                      <div className="mt-2 pt-1.5 border-t border-slate-800/80 text-[10px] text-slate-500 flex gap-3">
                        <span>{m.metrics.tool_calls} tools</span>
                        <span>{(m.metrics.latency_ms / 1000).toFixed(1)}s</span>
                        <span>{m.metrics.model}</span>
                      </div>
                    )}
                  </div>
                </div>
              )
            })}
            <div ref={chatEndRef} />
          </div>

          {/* Chat Input Bar */}
          <form
            onSubmit={(e) => {
              e.preventDefault()
              sendMessage()
            }}
            className="p-3 border-t border-slate-800 bg-slate-900/80 flex items-center gap-2"
          >
            <button
              type="button"
              onClick={toggleVoiceInput}
              title="Voice Ordering (English / Hinglish)"
              className={`p-2.5 rounded-xl border transition cursor-pointer ${
                listening
                  ? 'bg-red-500 border-red-400 text-white animate-pulse'
                  : 'bg-slate-800 border-slate-700 text-slate-300 hover:bg-slate-700'
              }`}
            >
              {listening ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
            </button>
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              disabled={streaming}
              placeholder="Ask Genie... e.g. 'spicy veg under ₹300 in 30 min' or 'make it two'"
              className="flex-1 bg-slate-950 border border-slate-700 focus:border-orange-500 outline-none rounded-xl px-4 py-2.5 text-sm text-white"
            />
            <button
              type="submit"
              disabled={streaming || !input.trim()}
              className="px-4 py-2.5 rounded-xl bg-orange-500 hover:bg-orange-600 disabled:opacity-40 text-white font-medium text-sm flex items-center gap-1.5 cursor-pointer"
            >
              <Send className="w-4 h-4" /> Send
            </button>
          </form>
        </main>

        {/* Right: Live Cart & Live Order Tracker Panel */}
        <aside className="w-80 lg:w-96 border-l border-slate-800 bg-slate-900/50 flex flex-col shrink-0">
          <div className="flex border-b border-slate-800 text-xs font-medium">
            <button
              onClick={() => setRightTab('cart')}
              className={`flex-1 py-3 flex items-center justify-center gap-1.5 cursor-pointer ${
                rightTab === 'cart' ? 'text-orange-400 border-b-2 border-orange-400' : 'text-slate-400'
              }`}
            >
              <ShoppingBag className="w-3.5 h-3.5" />
              Cart ({cart?.item_count || 0})
            </button>
            <button
              onClick={() => setRightTab('orders')}
              className={`flex-1 py-3 flex items-center justify-center gap-1.5 cursor-pointer ${
                rightTab === 'orders' ? 'text-orange-400 border-b-2 border-orange-400' : 'text-slate-400'
              }`}
            >
              <Truck className="w-3.5 h-3.5" />
              Orders ({orders.length})
            </button>
          </div>

          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            {rightTab === 'cart' ? (
              !cart || cart.empty ? (
                <div className="text-center py-12 text-slate-500 text-xs">
                  <ShoppingBag className="w-8 h-8 mx-auto mb-2 opacity-40" />
                  Your cart is empty.<br />Ask Genie to find & add dishes safely!
                </div>
              ) : (
                <>
                  <div className="flex items-start justify-between">
                    <div>
                      <div className="text-sm font-semibold text-white">{cart.restaurant_name}</div>
                      <div className="text-xs text-slate-400">ETA ~{cart.eta_minutes} mins</div>
                    </div>
                    <button
                      onClick={handleClearCart}
                      className="text-slate-500 hover:text-red-400 cursor-pointer"
                      title="Clear cart"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>

                  <div className="space-y-2">
                    {cart.items.map((item) => (
                      <div
                        key={item.dish_id}
                        className="p-2.5 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between gap-2"
                      >
                        <div className="min-w-0">
                          <div className="text-xs font-medium text-white truncate">{item.name}</div>
                          <div className="text-[11px] text-slate-400">
                            ₹{item.unit_price} × {item.quantity} = ₹{item.line_total}
                          </div>
                        </div>
                        <div className="flex items-center gap-1 shrink-0">
                          <button
                            onClick={() => updateCartQty(item.dish_id, item.quantity - 1)}
                            className="p-1 rounded bg-slate-800 hover:bg-slate-700 cursor-pointer"
                          >
                            <Minus className="w-3 h-3" />
                          </button>
                          <span className="text-xs w-5 text-center">{item.quantity}</span>
                          <button
                            onClick={() => updateCartQty(item.dish_id, item.quantity + 1)}
                            className="p-1 rounded bg-slate-800 hover:bg-slate-700 cursor-pointer"
                          >
                            <Plus className="w-3 h-3" />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>

                  {cart.requires_high_value_confirm && (
                    <div className="p-2.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-300 text-xs">
                      High-value order (&gt; ₹2,000): Genie requires double confirmation in code before placing.
                    </div>
                  )}

                  <div className="p-3 rounded-xl bg-slate-950 border border-slate-800 space-y-1.5 text-xs">
                    <div className="flex justify-between text-slate-400">
                      <span>Deliver to</span>
                      <span className="text-slate-200 text-right max-w-[180px] truncate">{cart.delivery_address}</span>
                    </div>
                    <div className="flex justify-between text-sm font-bold text-white pt-1 border-t border-slate-800">
                      <span>Subtotal</span>
                      <span>₹{cart.subtotal}</span>
                    </div>
                  </div>

                  <button
                    onClick={() => sendMessage('Preview my order')}
                    disabled={streaming}
                    className="w-full py-2.5 rounded-xl bg-orange-500 hover:bg-orange-600 text-white text-xs font-semibold cursor-pointer"
                  >
                    Preview Order with Genie
                  </button>
                </>
              )
            ) : (
              <div className="space-y-3">
                {activeOrder && activeOrder.status !== 'DELIVERED' && activeOrder.status !== 'CANCELLED' && (
                  <div className="p-3.5 rounded-xl bg-emerald-950/30 border border-emerald-500/30 space-y-2.5">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold text-emerald-300">Live Order Tracker</span>
                      <span className="text-[11px] font-mono text-slate-400">{activeOrder.id}</span>
                    </div>
                    <div className="text-xs text-white font-medium">
                      {activeOrder.restaurant_name} · ₹{activeOrder.total}
                    </div>
                    <div className="flex items-center gap-1">
                      {LIFECYCLE.map((step, i) => {
                        const activeIdx = LIFECYCLE.indexOf(activeOrder.status)
                        const reached = i <= activeIdx
                        return (
                          <div key={step} className="flex-1">
                            <div
                              className={`h-1.5 rounded-full ${
                                reached ? 'bg-emerald-400' : 'bg-slate-800'
                              }`}
                            />
                          </div>
                        )
                      })}
                    </div>
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="text-emerald-300 font-semibold">{activeOrder.status}</span>
                      <span className="text-slate-400">
                        ~{activeOrder.remaining_eta_minutes} min left
                      </span>
                    </div>
                    {activeOrder.cancellable && (
                      <button
                        onClick={() => handleCancelOrder(activeOrder.id)}
                        className="w-full py-1.5 rounded-lg bg-red-500/20 border border-red-500/40 text-red-300 text-xs hover:bg-red-500/30 cursor-pointer"
                      >
                        Cancel Order
                      </button>
                    )}
                  </div>
                )}

                {orders.length === 0 ? (
                  <div className="text-center py-12 text-slate-500 text-xs">No orders yet.</div>
                ) : (
                  orders.map((ord) => (
                    <div
                      key={ord.id}
                      className="p-3 rounded-xl bg-slate-950 border border-slate-800 space-y-1.5 text-xs"
                    >
                      <div className="flex justify-between">
                        <span className="font-semibold text-white">{ord.restaurant_name}</span>
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                            ord.status === 'CANCELLED'
                              ? 'bg-red-500/20 text-red-300'
                              : ord.status === 'DELIVERED'
                              ? 'bg-emerald-500/20 text-emerald-300'
                              : 'bg-orange-500/20 text-orange-300'
                          }`}
                        >
                          {ord.status}
                        </span>
                      </div>
                      <div className="text-slate-400">
                        {ord.items?.map((i) => `${i.quantity}x ${i.name}`).join(', ')}
                      </div>
                      <div className="flex justify-between text-slate-500 pt-1">
                        <span className="font-mono">{ord.id}</span>
                        <span className="text-slate-200 font-medium">₹{ord.total}</span>
                      </div>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>
        </aside>
      </div>

      {/* MCP Connect Modal */}
      {showMcpModal && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="w-full max-w-lg bg-slate-900 border border-slate-700 rounded-2xl p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-white flex items-center gap-2">
                <KeyRound className="w-4 h-4 text-indigo-400" /> Connect Any MCP Client
              </h3>
              <button onClick={() => setShowMcpModal(false)} className="text-slate-400 hover:text-white cursor-pointer">
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-slate-400">
              Use this Streamable HTTP endpoint and your personal Bearer token in Claude Desktop, Cursor, or MCP Inspector:
            </p>
            <div className="space-y-2 text-xs">
              <div>
                <div className="text-slate-400 mb-1">MCP Endpoint URL</div>
                <div className="font-mono bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-indigo-300 select-all">
                  {mcpUrl}
                </div>
              </div>
              <div>
                <div className="text-slate-400 mb-1">Your Bearer Token</div>
                <div className="flex gap-2">
                  <div className="flex-1 font-mono bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-emerald-300 truncate">
                    {token}
                  </div>
                  <button
                    onClick={copyToken}
                    className="px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-white flex items-center gap-1 cursor-pointer"
                  >
                    {copied ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                    {copied ? 'Copied' : 'Copy'}
                  </button>
                </div>
              </div>
              <div>
                <div className="text-slate-400 mb-1">MCP Client Header</div>
                <pre className="font-mono bg-slate-950 border border-slate-800 rounded-lg p-3 text-[11px] text-slate-300 overflow-x-auto">
{`Authorization: Bearer ${token}`}
                </pre>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Profile Editor Modal */}
      {showProfileModal && (
        <ProfileModal
          user={user}
          onClose={() => setShowProfileModal(false)}
          onSave={handleSaveProfile}
        />
      )}
    </div>
  )
}

function ProfileModal({ user, onClose, onSave }) {
  const [city, setCity] = useState(user.city)
  const [address, setAddress] = useState(user.address)
  const [diet, setDiet] = useState(user.diet)
  const [allergens, setAllergens] = useState(user.allergens || [])
  const [defaultBudget, setDefaultBudget] = useState(user.default_budget || 500)

  const toggleAllergen = (a) =>
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]))

  return (
    <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-slate-900 border border-slate-700 rounded-2xl p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="font-bold text-white">Profile & Guardrails</h3>
          <button onClick={onClose} className="text-slate-400 hover:text-white cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="space-y-3 text-sm">
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="text-xs text-slate-400">City</label>
              <select
                value={city}
                onChange={(e) => setCity(e.target.value)}
                className="w-full mt-1 bg-slate-950 border border-slate-700 rounded-lg px-2 py-2 text-white"
              >
                {CITIES.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="text-xs text-slate-400">Diet</label>
              <select
                value={diet}
                onChange={(e) => setDiet(e.target.value)}
                className="w-full mt-1 bg-slate-950 border border-slate-700 rounded-lg px-2 py-2 text-white"
              >
                {DIETS.map((d) => (
                  <option key={d} value={d}>{d}</option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="text-xs text-slate-400">Delivery Address</label>
            <input
              type="text"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              className="w-full mt-1 bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-white"
            />
          </div>

          <div>
            <label className="text-xs text-slate-400">Blocked Allergens</label>
            <div className="flex flex-wrap gap-1.5 mt-1.5">
              {ALLERGEN_OPTIONS.map((a) => (
                <button
                  type="button"
                  key={a}
                  onClick={() => toggleAllergen(a)}
                  className={`px-2.5 py-1 rounded-full text-xs border cursor-pointer ${
                    allergens.includes(a)
                      ? 'bg-red-500/20 border-red-500 text-red-300'
                      : 'bg-slate-950 border-slate-700 text-slate-400'
                  }`}
                >
                  {a}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="text-xs text-slate-400">Default Budget (₹)</label>
            <input
              type="number"
              value={defaultBudget}
              onChange={(e) => setDefaultBudget(Number(e.target.value))}
              className="w-full mt-1 bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-white"
            />
          </div>
        </div>

        <button
          onClick={() =>
            onSave({ city, address, diet, allergens, default_budget: Number(defaultBudget) || 500 })
          }
          className="w-full py-2.5 rounded-xl bg-orange-500 hover:bg-orange-600 text-white font-semibold text-sm cursor-pointer"
        >
          Save Profile
        </button>
      </div>
    </div>
  )
}
