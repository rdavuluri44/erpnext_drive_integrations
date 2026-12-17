package hello;

/** The build VM's smoke test (P279). */
public final class Hello {
    private Hello() {
    }

    static String greeting() {
        return "hello from the build VM";
    }

    public static void main(String[] args) {
        System.out.println(greeting());
    }
}
