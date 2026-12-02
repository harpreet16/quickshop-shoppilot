'use client'

import { useCallback } from 'react'
import { useRouter } from 'next/navigation'
import { Flex } from '@chakra-ui/react'
import { Header, ChatInterface } from '@/components'
import { useChat } from '@/hooks/useChat'
import { useHealth } from '@/hooks/useHealth'

export default function Home() {
  const { messages, isLoading, liveToolCalls, awaitingAnswer, sendMessage, answerQuestion, clearMessages } = useChat()
  const health = useHealth()
  const router = useRouter()

  // End chat and the logo both finish the session and return to the homepage.
  const endChat = useCallback(() => {
    clearMessages()
    router.push('/')
    window.scrollTo({ top: 0 })
  }, [clearMessages, router])

  return (
    <Flex direction="column" minH="100vh">
      <Header
        onLogoClick={endChat}
        onEndChat={endChat}
        chatActive={messages.length > 0 || isLoading}
        health={health}
      />
      <Flex as="main" direction="column" flex={1}>
        <ChatInterface
          messages={messages}
          isLoading={isLoading}
          liveToolCalls={liveToolCalls}
          awaitingAnswer={awaitingAnswer}
          onSendMessage={sendMessage}
          onAnswer={answerQuestion}
        />
      </Flex>
    </Flex>
  )
}
