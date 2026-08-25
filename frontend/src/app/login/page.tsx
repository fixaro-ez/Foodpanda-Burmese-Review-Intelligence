"use client"

import { useState } from "react"
import { useRouter } from "next/navigation"
import { BarChart3 } from "lucide-react"
import { createClient } from "@/lib/supabase/client"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card"
import { useToast } from "@/components/ui/toast"
import { validateEmail } from "@/lib/auth-validation"
import { getAuthErrorMessage } from "@/lib/auth-errors"

type PendingAction = "login" | "signup" | "reset" | null
type AuthMessage = { kind: "error" | "success"; text: string }

export default function LoginPage() {
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [pendingAction, setPendingAction] = useState<PendingAction>(null)
  const [message, setMessage] = useState<AuthMessage | null>(null)
  const router = useRouter()
  const supabase = createClient()
  const { toast } = useToast()

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault()
    setMessage(null)

    if (!validateEmail(email)) {
      setMessage({ kind: "error", text: "Please enter a valid email address" })
      return
    }

    if (password.length < 6) {
      setMessage({ kind: "error", text: "Password must be at least 6 characters" })
      return
    }

    setPendingAction("login")

    try {
      const { error } = await supabase.auth.signInWithPassword({ email, password })

      if (error) {
        setMessage({ kind: "error", text: getAuthErrorMessage(error) })
        return
      }

      router.push("/dashboard")
    } catch (error) {
      setMessage({ kind: "error", text: getAuthErrorMessage(error) })
    } finally {
      setPendingAction(null)
    }
  }

  async function handleSignUp(e: React.FormEvent) {
    e.preventDefault()
    setMessage(null)

    if (!validateEmail(email)) {
      setMessage({ kind: "error", text: "Please enter a valid email address" })
      return
    }

    if (password.length < 6) {
      setMessage({ kind: "error", text: "Password must be at least 6 characters" })
      return
    }

    setPendingAction("signup")

    try {
      const { error } = await supabase.auth.signUp({ email, password })

      if (error) {
        setMessage({ kind: "error", text: getAuthErrorMessage(error) })
        return
      }

      setMessage({ kind: "success", text: "Check your email for a confirmation link." })
    } catch (error) {
      setMessage({ kind: "error", text: getAuthErrorMessage(error) })
    } finally {
      setPendingAction(null)
    }
  }

  async function handleForgotPassword() {
    setMessage(null)

    if (!email) {
      toast({
        title: "Email required",
        description: "Please enter your email address first",
        variant: "destructive",
      })
      return
    }

    if (!validateEmail(email)) {
      toast({
        title: "Invalid email",
        description: "Please enter a valid email address",
        variant: "destructive",
      })
      return
    }

    setPendingAction("reset")

    try {
      const { error } = await supabase.auth.resetPasswordForEmail(email, {
        redirectTo: `${window.location.origin}/auth/callback?next=/reset-password`,
      })

      if (error) {
        toast({
          title: "Password reset unavailable",
          description: getAuthErrorMessage(error),
          variant: "destructive",
        })
        return
      }

      toast({
        title: "Password reset email sent",
        description: "Check your inbox for reset instructions",
        variant: "success",
      })
    } catch (error) {
      toast({
        title: "Password reset unavailable",
        description: getAuthErrorMessage(error),
        variant: "destructive",
      })
    } finally {
      setPendingAction(null)
    }
  }

  const isPending = pendingAction !== null

  return (
    <main className="flex min-h-screen items-center justify-center p-4">
      <Card className="w-full max-w-md">
        <CardHeader className="text-center">
          <div className="flex justify-center mb-2">
            <div className="rounded-lg bg-primary/10 p-3">
              <BarChart3 className="h-8 w-8 text-primary" />
            </div>
          </div>
          <h1 className="text-xl font-semibold leading-none tracking-tight">
            Burmese Sentiment Analytics
          </h1>
          <CardDescription>Sign in to access the dashboard</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleLogin} className="space-y-4" aria-busy={isPending}>
            <div className="space-y-2">
              <Label htmlFor="email">Email</Label>
              <Input
                id="email"
                type="email"
                placeholder="you@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoFocus
                autoComplete="email"
                required
                disabled={isPending}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="password">Password</Label>
              <Input
                id="password"
                type="password"
                placeholder="Your password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                minLength={6}
                required
                disabled={isPending}
              />
            </div>

            {message && (
              <p
                role={message.kind === "success" ? "status" : "alert"}
                aria-live="polite"
                className={`text-sm ${message.kind === "success" ? "text-sentiment-positive-foreground" : "text-destructive"}`}
              >
                {message.text}
              </p>
            )}

            <div className="flex gap-2">
              <Button type="submit" className="flex-1" disabled={isPending}>
                {pendingAction === "login" ? "Signing in..." : "Sign In"}
              </Button>
              <Button
                type="button"
                variant="outline"
                className="flex-1"
                onClick={handleSignUp}
                disabled={isPending}
              >
                {pendingAction === "signup" ? "Creating account..." : "Sign Up"}
              </Button>
            </div>

            <Button
              type="button"
              variant="ghost"
              className="w-full text-sm text-muted-foreground hover:text-primary"
              onClick={handleForgotPassword}
              disabled={isPending}
            >
              {pendingAction === "reset" ? "Sending reset link..." : "Forgot password?"}
            </Button>
          </form>
        </CardContent>
      </Card>
    </main>
  )
}
