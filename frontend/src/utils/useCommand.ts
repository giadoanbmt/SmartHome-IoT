import type { Actuator, CommandBodies } from '@/api/types'
import { useDeviceStore } from '@/stores/devices'
import { useToastStore } from '@/stores/toast'
import { errorMessage } from './messages'

/** Sends a command to the current device and reports the outcome as a toast. */
export function useCommand() {
  const store = useDeviceStore()
  const toast = useToastStore()

  async function run<A extends Actuator>(actuator: A, body: CommandBodies[A], successText: string): Promise<boolean> {
    const device = store.current
    if (!device) return false
    try {
      await store.sendCommand(device.id, actuator, body)
      toast.push('success', successText)
      return true
    } catch (err) {
      toast.push('danger', errorMessage(err), 6000)
      return false
    }
  }

  return { run }
}
