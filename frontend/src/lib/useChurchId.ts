"use client";
import { useParams } from "next/navigation";
export function useChurchId(): string { return useParams<{ id: string }>().id; }
